// SPDX-License-Identifier: GPL-2.0-only
/*
 * The AT port. The modem speaks Samsung's own IPC; the modem daemon translates
 * it for ModemManager, which wants a real tty with a parent device. This is
 * the pipe between the two:
 *
 *   /dev/ttySIPC0	for ModemManager
 *   /dev/umts_at	for the daemon: read() what was written to the tty,
 *			write() what the tty shall read
 *
 * ttySIPC0 and the rmnet devices exist only while the daemon holds umts_at
 * open. ModemManager looks at a port once, when it appears; this way it
 * appears when there is somebody to answer, and goes when the daemon does.
 *
 * The idea of a tty bridge is from s5000ap-attty.c of the Galaxy S10 modem
 * project (github.com/benoirczar-ml/galaxy-s10-shannon-modem-aarch64-nura,
 * GPL-2.0).
 */
#include <linux/err.h>
#include <linux/fs.h>
#include <linux/poll.h>
#include <linux/slab.h>
#include <linux/tty.h>
#include <linux/tty_flip.h>
#include <linux/uaccess.h>

#include "sipc.h"

/* ---- ModemManager's side ---- */

static struct sipc *tty_sipc(struct tty_struct *tty)
{
	return container_of(tty->port, struct sipc, tty_port);
}

static int at_tty_install(struct tty_driver *drv, struct tty_struct *tty)
{
	struct sipc *s = drv->driver_state;
	int ret;

	if (!try_module_get(s->ops->owner))
		return -ENODEV;
	ret = tty_port_install(&s->tty_port, drv, tty);
	if (ret)
		module_put(s->ops->owner);
	return ret;
}

static void at_tty_cleanup(struct tty_struct *tty)
{
	module_put(tty_sipc(tty)->ops->owner);
}

static int at_tty_open(struct tty_struct *tty, struct file *f)
{
	return tty_port_open(tty->port, tty, f);
}

static void at_tty_close(struct tty_struct *tty, struct file *f)
{
	tty_port_close(tty->port, tty, f);
}

static void at_tty_hangup(struct tty_struct *tty)
{
	tty_port_hangup(tty->port);
}

static ssize_t at_tty_write(struct tty_struct *tty, const u8 *buf, size_t count)
{
	struct sipc *s = tty_sipc(tty);

	count = kfifo_in_spinlocked(&s->at_fifo, buf, count, &s->at_fifo_lock);
	if (count)
		wake_up_interruptible(&s->at_wq);
	return count;
}

static unsigned int at_tty_write_room(struct tty_struct *tty)
{
	return kfifo_avail(&tty_sipc(tty)->at_fifo);
}

static const struct tty_operations at_tty_ops = {
	.install = at_tty_install,
	.cleanup = at_tty_cleanup,
	.open = at_tty_open,
	.close = at_tty_close,
	.hangup = at_tty_hangup,
	.write = at_tty_write,
	.write_room = at_tty_write_room,
};

static const struct tty_port_operations at_port_ops = { };

/* ---- the daemon's side ---- */

static int at_open(struct inode *inode, struct file *f)
{
	struct sipc *s = container_of(f->private_data, struct sipc, at_misc);
	struct device *dev;
	int ret;

	if (!try_module_get(s->ops->owner))
		return -ENODEV;
	mutex_lock(&s->at_lock);
	if (s->at_open) {
		ret = -EBUSY;
		goto err;
	}
	kfifo_reset(&s->at_fifo);
	dev = tty_port_register_device(&s->tty_port, s->tty_drv, 0, s->dev);
	if (IS_ERR(dev)) {
		ret = PTR_ERR(dev);
		goto err;
	}
	ret = sipc_net_add(s);
	if (ret) {
		tty_unregister_device(s->tty_drv, 0);
		goto err;
	}
	s->at_open = true;
	mutex_unlock(&s->at_lock);
	f->private_data = s;
	return stream_open(inode, f);

err:
	mutex_unlock(&s->at_lock);
	module_put(s->ops->owner);
	return ret;
}

static int at_release(struct inode *inode, struct file *f)
{
	struct sipc *s = f->private_data;

	mutex_lock(&s->at_lock);
	sipc_net_remove(s);
	tty_port_tty_vhangup(&s->tty_port);
	tty_unregister_device(s->tty_drv, 0);
	s->at_open = false;
	mutex_unlock(&s->at_lock);
	module_put(s->ops->owner);
	return 0;
}

static ssize_t at_read(struct file *f, char __user *buf, size_t count, loff_t *pos)
{
	struct sipc *s = f->private_data;
	u8 tmp[256];
	ssize_t ret;
	size_t n;

	if (!count)
		return 0;
	while (!(n = kfifo_out_spinlocked(&s->at_fifo, tmp, min(count, sizeof(tmp)),
					  &s->at_fifo_lock))) {
		if (f->f_flags & O_NONBLOCK)
			return -EAGAIN;
		ret = wait_event_interruptible(s->at_wq, !kfifo_is_empty(&s->at_fifo));
		if (ret)
			return ret;
	}
	tty_port_tty_wakeup(&s->tty_port);
	return copy_to_user(buf, tmp, n) ? -EFAULT : n;
}

static ssize_t at_write(struct file *f, const char __user *buf, size_t count, loff_t *pos)
{
	struct sipc *s = f->private_data;
	size_t done;
	u8 *tmp;

	count = min_t(size_t, count, SZ_4K);
	/* nobody has the port open: an unread answer is no answer */
	if (!count || !tty_port_initialized(&s->tty_port))
		return count;
	tmp = memdup_user(buf, count);
	if (IS_ERR(tmp))
		return PTR_ERR(tmp);
	done = tty_insert_flip_string(&s->tty_port, tmp, count);
	tty_flip_buffer_push(&s->tty_port);
	kfree(tmp);
	return done ?: -EAGAIN;
}

static __poll_t at_poll(struct file *f, poll_table *wait)
{
	struct sipc *s = f->private_data;

	poll_wait(f, &s->at_wq, wait);
	return EPOLLOUT | EPOLLWRNORM |
	       (kfifo_is_empty(&s->at_fifo) ? 0 : EPOLLIN | EPOLLRDNORM);
}

static const struct file_operations at_fops = {
	.owner = THIS_MODULE,
	.open = at_open,
	.release = at_release,
	.read = at_read,
	.write = at_write,
	.poll = at_poll,
};

int sipc_tty_add(struct sipc *s)
{
	struct tty_driver *drv;
	int ret;

	mutex_init(&s->at_lock);
	spin_lock_init(&s->at_fifo_lock);
	INIT_KFIFO(s->at_fifo);
	init_waitqueue_head(&s->at_wq);

	drv = tty_alloc_driver(1, TTY_DRIVER_REAL_RAW | TTY_DRIVER_DYNAMIC_DEV |
			       TTY_DRIVER_RESET_TERMIOS);
	if (IS_ERR(drv))
		return PTR_ERR(drv);
	drv->driver_name = "samsung_sipc";
	drv->name = "ttySIPC";
	drv->type = TTY_DRIVER_TYPE_SERIAL;
	drv->subtype = SERIAL_TYPE_NORMAL;
	drv->init_termios = tty_std_termios;
	drv->init_termios.c_iflag = 0;
	drv->init_termios.c_oflag = 0;
	drv->init_termios.c_cflag = B115200 | CS8 | CREAD | HUPCL | CLOCAL;
	drv->init_termios.c_lflag = 0;
	drv->driver_state = s;
	tty_set_operations(drv, &at_tty_ops);
	tty_port_init(&s->tty_port);
	s->tty_port.ops = &at_port_ops;

	ret = tty_register_driver(drv);
	if (ret)
		goto err_port;
	s->tty_drv = drv;

	s->at_misc.minor = MISC_DYNAMIC_MINOR;
	s->at_misc.name = "umts_at";
	s->at_misc.fops = &at_fops;
	s->at_misc.parent = s->dev;
	s->at_misc.mode = 0600;
	ret = misc_register(&s->at_misc);
	if (ret)
		goto err_drv;
	return 0;

err_drv:
	tty_unregister_driver(drv);
err_port:
	tty_port_destroy(&s->tty_port);
	tty_driver_kref_put(drv);
	return ret;
}

void sipc_tty_remove(struct sipc *s)
{
	misc_deregister(&s->at_misc);
	tty_unregister_driver(s->tty_drv);
	tty_port_destroy(&s->tty_port);
	tty_driver_kref_put(s->tty_drv);
}
