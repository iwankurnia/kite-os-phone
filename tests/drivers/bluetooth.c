/*
 * The rings Bluetooth shares with the radio chip (drivers/misc/samsung/scsc_bt: scsc_shm.c, scsc_avdtp_detect.c), with a chip
 * that is honest first and then is not: positions outside the ring, lengths that are not so, a crash that is only said.
 * Every wait and every loop has an end here: a test that does not come back is ended by alarm().
 */
#include "as-program.h"
#include <fcntl.h>
#include <poll.h>
#include <signal.h>
#include <unistd.h>

typedef struct { int n; } atomic_t;
#define atomic_read(a) READ_ONCE((a)->n)
#define atomic_inc(a) ((a)->n++)
#define atomic_dec(a) ((a)->n--)
#define atomic_set(a, v) ((a)->n = (v))
#define atomic_inc_return(a) (++(a)->n)
typedef struct { int held; } spinlock_t;
typedef struct { int unused; } wait_queue_head_t;
typedef struct { int unused; } poll_table;
struct completion { int unused; };
struct wake_lock { bool on; };
struct cdev { int unused; };
struct class;
struct device;
struct file { int f_flags; };
struct file_operations;
struct work_struct { int unused; };
#define wake_lock_active(w) ((w)->on)
#define wake_lock(w) ((w)->on = true)
#define wake_unlock(w) ((w)->on = false)
#define wake_lock_timeout(w, t) ((w)->on = true)
#define wake_up(q) do { } while (0)
#define poll_wait(f, q, w) do { } while (0)
#define uninitialized_var(x) x

/* somebody else's packet, just when this lock is let go */
static spinlock_t *when_let_go;
static void (*then)(void);
#define spin_lock_init(l) ((l)->held = 0)
#define spin_lock(l) do { check(!(l)->held); (l)->held = 1; } while (0)
static void spin_unlock(spinlock_t *l)
{
	check(l->held);
	l->held = 0;
	if (l == when_let_go) {
		when_let_go = NULL;
		then();
	}
}

/* the chip's turn, whenever the driver waits */
static unsigned long jiffies = 1000;
static void (*chip)(void);
static int waits;
#define wait_event_interruptible(q, cond) ({ \
	while (!(cond)) { check(++waits < 1000); jiffies++; if (chip) chip(); } \
	0; })
#define wait_event_interruptible_timeout(q, cond, t) ({ \
	long _left = (t); \
	if (!(cond)) \
		while (_left > 0 && !(cond)) { waits++; jiffies++; _left--; if (chip) chip(); } \
	(cond) ? (_left > 0 ? _left : 1) : 0; })

#define SCSC_TAG_DEBUG(...) do { } while (0)
#define SCSC_TAG_INFO(...) do { } while (0)
#define SCSC_TAG_WARNING(...) do { } while (0)
#define SCSC_TAG_ERR(...) do { } while (0)
typedef uint32_t scsc_mifram_ref;
struct scsc_service { int unused; };
struct scsc_mx;
enum scsc_mifintr_target { SCSC_MIFINTR_TARGET_R4 = 0 };
static struct BSMHCP_PROTOCOL *shared;
static int bells[32];
#define scsc_service_mifintrbit_register_tohost(s, h, d) 3
#define scsc_service_mifintrbit_alloc_fromhost(s, t) (5)
#define scsc_service_mifintrbit_unregister_tohost(s, b) check((b) == 3)
#define scsc_service_mifintrbit_free_fromhost(s, b, t) check((b) == 5)
#define scsc_service_mifintrbit_bit_clear(s, b) do { } while (0)
#define scsc_service_mifintrbit_bit_set(s, b, t) (check((b) == 5), bells[b]++)
#define scsc_service_force_panic(s) do { } while (0)
#define scsc_mx_service_mif_addr_to_ptr(s, r) ((void *)shared)

#include "scsc_bt_priv.h"
void scsc_avdtp_detect_exit(void);
#include "scsc_shm.c"
#include "scsc_avdtp_detect.c"

struct scsc_bt_service bt_service;
static struct file file;
#define LEN 1029			/* rx_buf of scsc_bluez.c */
static u8 *buf;				/* a block of its own: the sanitiser sees each byte behind it */

static ssize_t rx(void)
{
	alarm(5);
	memset(buf, 0xee, LEN);
	waits = 0;
	return scsc_bt_shm_h4_read(&file, (char *)buf, LEN, NULL);
}

static void on(void)
{
	scsc_bt_shm_exit();
	scsc_avdtp_detect_exit();
	atomic_set(&bt_service.error_count, 0);
	bt_service.read_offset = bt_service.read_operation = bt_service.read_index = 0;	/* scsc_bt_h4_release() */
	bt_service.h4_write_offset = 0;
	bt_service.mailbox_hci_evt_write = bt_service.mailbox_acl_rx_write = 0;
	bt_service.mailbox_acl_free_write = bt_service.mailbox_iq_report_write = 0;
	chip = NULL;
	check(!scsc_bt_shm_init());
}

static void event(int type, int handle, u8 code, u8 params)
{
	struct BSMHCP_TD_HCI_EVT *td = &shared->hci_evt_transfer_ring[shared->header.mailbox_hci_evt_write];

	td->event_type = type;
	td->hci_connection_handle = handle;
	td->length = params + 2;
	memset(td->data, 0x11, sizeof(td->data));
	td->data[0] = code;
	td->data[1] = params;
	shared->header.mailbox_hci_evt_write = (shared->header.mailbox_hci_evt_write + 1) % BSMHCP_TRANSFER_RING_EVT_SIZE;
}

static struct BSMHCP_TD_ACL_RX *acl(int handle, int len)
{
	struct BSMHCP_TD_ACL_RX *td = &shared->acl_rx_transfer_ring[shared->header.mailbox_acl_rx_write];

	memset(td, 0, sizeof(*td));
	td->hci_connection_handle = handle;
	td->length = len;
	td->packet_boundary = 2;
	memset(td->data, 0x22, sizeof(td->data));
	shared->header.mailbox_acl_rx_write = (shared->header.mailbox_acl_rx_write + 1) % BSMHCP_TRANSFER_RING_ACL_SIZE;
	return td;
}

/* the hardware error event, and then nothing more: hci_reset_dev() */
static void ends(void)
{
	static const u8 error[] = { 4, 0x10, 1, 0 };

	check(rx() == 4 && !memcmp(buf, error, 4));
	check(rx() == -EIO);
}

static void in_use(void)
{
	static u8 out[1 + 4 + 40] = { 2, 0x42, 0x20, 40, 0, 36, 0, 0x40, 0 };
	int i;

	puts("in use");
	on();
	event(BSMHCP_EVENT_TYPE_CONNECTED, 0x42, 3, 11);
	check(rx() == 14 && buf[0] == 4 && buf[1] == 3 && buf[2] == 11 && buf[13] == 0x11 && buf[14] == 0xee);
	check(shared->header.mailbox_hci_evt_read == 1);
	/* data in both directions, more than once round the ring */
	for (i = 0; i < 70; i++) {
		acl(0x42, i);
		check(rx() == 5 + i && buf[0] == 2 && buf[1] == 0x42 && buf[2] == 0x20 && buf[3] == i && buf[5 + i] == 0xee);
		check(scsc_bt_shm_h4_write(&file, (char *)out, sizeof(out), NULL) == sizeof(out));
		check(shared->acl_tx_data_transfer_ring[i % 32].hci_connection_handle == 0x42);
		check(shared->acl_tx_data_transfer_ring[i % 32].length == 40 && shared->acl_tx_data_transfer_ring[i % 32].flags == 0x21);
		shared->header.mailbox_acl_tx_read = shared->header.mailbox_acl_tx_write;
		shared->acl_tx_free_transfer_ring[i % 32] = (struct BSMHCP_TD_ACL_TX_FREE) {
			.buffer_index = shared->acl_tx_data_transfer_ring[i % 32].buffer_index, .hci_connection_handle = 0x42 };
		shared->header.mailbox_acl_free_write = (i + 1) % 32;
		check(rx() == 8 && buf[0] == 4 && buf[1] == 0x13 && buf[3] == 1 && buf[4] == 0x42 && buf[6] == 1);
	}
	/* a connection ends: data that is still under way comes before the news */
	acl(0x42, 7);
	acl(0x42, 0)->disconnected = 1;
	event(BSMHCP_EVENT_TYPE_DISCONNECTED, 0x42, 5, 4);
	check(rx() == 12 && rx() == 7 && buf[1] == 5);
	check(!atomic_read(&bt_service.error_count));
}

/* many reports at once (a room full of beacons): they fill the buffer to the last byte, and there is one more */
static void full_buffer(void)
{
	puts("a buffer that is exactly full");
	on();
	event(0, 0, 0x3e, 255);
	event(0, 0, 0x3e, 255);
	event(0, 0, 0x3e, 255);
	event(0, 0, 0x3e, 252);		/* 3 * 258 + 255 = 1029 */
	event(0, 0, 0x3e, 200);
	check(rx() == LEN);
	check(rx() == 203 && buf[0] == 4 && buf[2] == 200);
}

static void late_connection(void)
{
	event(BSMHCP_EVENT_TYPE_NONE, 0, 0x0e, 4);
	event(BSMHCP_EVENT_TYPE_CONNECTED, 0x42, 3, 11);
	chip = NULL;
}

static void rings_for_nothing(void)
{
	shared->header.mailbox_hci_evt_write = (shared->header.mailbox_hci_evt_write + 1) % BSMHCP_TRANSFER_RING_EVT_SIZE;
}

static void paused(void)
{
	int i;

	puts("both rings wait for each other");
	on();
	event(BSMHCP_EVENT_TYPE_CONNECTED, 0x41, 3, 11);
	check(rx() == 14);
	event(BSMHCP_EVENT_TYPE_DISCONNECTED, 0x41, 5, 4);	/* its last data has not come */
	acl(0x42, 9);						/* data of one nobody has heard of */
	chip = late_connection;
	check(rx() == 14 && buf[1] == 3 && buf[14] == 0xee);
	check(rx() == 14 && buf[0] == 2 && buf[1] == 0x42);
	check(!atomic_read(&bt_service.error_count));

	/* the same, and the chip rings again and again without saying anything: a second, not for ever */
	on();
	for (i = 0; i < BSMHCP_TRANSFER_RING_EVT_SIZE; i++)
		event(0, 0, 0x0e, 4);
	on();
	bt_service.hci_event_paused = bt_service.acldata_paused = true;
	for (i = 0; i < BSMHCP_TRANSFER_RING_EVT_SIZE; i++)
		shared->hci_evt_transfer_ring[i] = (struct BSMHCP_TD_HCI_EVT) { .length = 6, .data = { 0x0e, 4 } };
	chip = rings_for_nothing;
	ends();
	check(waits <= HZ + 1);
}

static void next_start(void)
{
	puts("an event handed out early is forgotten with the start it belongs to");
	on();
	bt_service.processed[0] = true;
	on();
	event(0, 0, 0x0e, 4);
	check(rx() == 7);
}

static void lies(void)
{
	volatile uint32_t *position[] = { &shared->header.mailbox_hci_evt_write, &shared->header.mailbox_acl_rx_write,
		&shared->header.mailbox_acl_free_write, &shared->header.mailbox_iq_report_write };
	static const u32 wrong[] = { 32, 33, 1000, 0xffffffff };
	size_t i, j;

	puts("a chip that lies");
	for (i = 0; i < ARRAY_SIZE(position); i++)
		for (j = 0; j < ARRAY_SIZE(wrong); j++) {
			on();
			*position[i] = wrong[j];
			ends();
		}
	/* lengths */
	on();
	event(0, 0, 0x0e, 4);
	shared->hci_evt_transfer_ring[0].length = 0xffff;
	ends();
	on();
	event(BSMHCP_EVENT_TYPE_CONNECTED, 0x42, 3, 11);
	check(rx() == 14);
	acl(0x42, 1025);
	ends();
	/* handles */
	on();
	event(BSMHCP_EVENT_TYPE_CONNECTED, 0xffff, 3, 11);
	ends();
	on();
	acl(0xffff, 10);
	ends();
	/* it says that it has crashed, and nothing happens */
	on();
	shared->header.panic_deathbed_confession = 1;
	ends();
	/* a packet in two halves, and the chip writes over it in between */
	on();
	event(0, 0, 0x3e, 255);
	event(0, 0, 0x3e, 255);
	event(0, 0, 0x3e, 255);
	event(0, 0, 0x3e, 255);
	check(rx() == LEN);
	memset(shared->hci_evt_transfer_ring, 0xff, sizeof(shared->hci_evt_transfer_ring));
	check(rx() == 3 && buf[0] == 0x11 && buf[2] == 0x11);
}

/* L2CAP, on the signalling channel: length, channel 1, code, id, length, two channels, result, status */
static void l2cap(u8 code, u16 a, u16 b, bool tx)
{
	u8 d[16] = { 12, 0, 1, 0, code, 1, 8, 0, a & 0xff, a >> 8, b & 0xff, b >> 8 };

	scsc_avdtp_detect_rxtx(0x42, d, sizeof(d), tx);
}

static void they_close_too(void)
{
	l2cap(6, 0x40, 0x50, false);
}

static void both_close(void)
{
	puts("both ends close the headphones' channel at the same moment");
	on();
	l2cap(2, 0x19, 0x40, true);	/* we ask for AVDTP, our channel 0x40 */
	l2cap(3, 0x50, 0x40, false);	/* granted, theirs is 0x50 */
	check(bt_service.avdtp_detect.connections);
	when_let_go = &bt_service.avdtp_detect.connections->lock;
	then = they_close_too;
	l2cap(6, 0x50, 0x40, true);
	check(!bt_service.avdtp_detect.connections);
}

int main(void)
{
	shared = calloc(1, sizeof(*shared));
	buf = malloc(LEN);
	in_use();
	full_buffer();
	paused();
	next_start();
	lies();
	both_close();
	puts("bluetooth: passed");
	return 0;
}
