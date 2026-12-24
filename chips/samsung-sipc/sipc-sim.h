/* SPDX-License-Identifier: GPL-2.0-only */
/* A modem in software on the other side of the shared memory, for tests */
#ifndef SIPC_SIM_H
#define SIPC_SIM_H

#include <linux/kfifo.h>
#include <linux/kthread.h>
#include <linux/wait.h>

#include "sipc.h"

#define SIM_IPC_SIZE	SZ_8M
#define SIM_DESC	2048

struct sim {
	struct sipc *s;
	const struct sipc_link_cfg *links;
	u8 *ipc;
	void *load;
	size_t load_size;
	struct task_struct *cpu;
	wait_queue_head_t wq;
	spinlock_t lock;
	DECLARE_KFIFO(in, u16, 64);
	bool running;
	u8 frame[4096];
	/* what it does wrong */
	bool bad_firmware, mute, wrong_answer, crash_early, hasty;
	/* what it saw */
	unsigned int holds, starts, stopped, prepared, data_bells;
	bool init_end;
	unsigned int sim_slots;
	/* a personality of its own; may be NULL. In the thread of its processor. */
	bool (*good_firmware)(struct sim *m, u32 boot, u32 main);
	void (*online)(struct sim *m);
	void (*work)(struct sim *m);
};

int sim_create(struct sim *m, struct device *dev, const struct sipc_config *cfg,
	       size_t load_size);
void sim_destroy(struct sim *m);

static inline u32 r32(struct sim *m, size_t off) { return READ_ONCE(*(u32 *)(m->ipc + off)); }
static inline void w32(struct sim *m, size_t off, u32 v) { WRITE_ONCE(*(u32 *)(m->ipc + off), v); }
static inline u16 r16(struct sim *m, size_t off) { return READ_ONCE(*(u16 *)(m->ipc + off)); }
static inline void w16(struct sim *m, size_t off, u16 v) { WRITE_ONCE(*(u16 *)(m->ipc + off), v); }

/* offset of a ring pointer: 0 ul read, 1 ul write, 2 dl read, 3 dl write */
size_t sim_ptr(struct sim *m, unsigned int which, unsigned int link);
size_t sim_desc(struct sim *m, unsigned int link, int dir);
size_t sim_vec(struct sim *m, unsigned int link, int dir);

void sim_ring(struct sim *m, u16 msg);
void sim_cmd(struct sim *m, u8 cmd);
void sim_put(struct sim *m, unsigned int link, const void *data, size_t len, u32 word);
void sim_frame(struct sim *m, unsigned int link, u8 flags, const void *ext,
	       size_t ext_len, const void *data, size_t len);
int sim_get(struct sim *m, unsigned int link, u8 *out, u32 *word);

#endif
