// SPDX-License-Identifier: GPL-2.0-only
/*
 * KMS on the Exynos 7885/7904 display path left running by the bootloader.
 *
 * S-Boot sets up everything (DECON0 in video mode, DSIM, the panel) and scans
 * out its splash buffer through DPU DMA channel G0. This driver keeps that
 * configuration and only exposes it as KMS: one CRTC/plane/connector with
 * the bootloader's mode and pixel format. A page flip writes the
 * framebuffer's address into the G0 base address register; DECON latches it
 * with a shadow update at the next frame start, which also raises the
 * interrupt used for vblank events.
 *
 * The panel of the Galaxy A8 has a memory of its own and shows it by itself
 * (MIPI command mode). DECON sends it a frame at each tearing-effect pulse for
 * as long as its trigger is unmasked. Samsung's driver unmasks it for a new
 * picture and masks it again once that is on its way, and so does this one:
 * with nothing moving on the screen DECON, the link and the memory rest, and
 * no interrupt comes. A picture therefore reaches the panel through a page flip
 * or DIRTYFB only, never by drawing into the buffer on screen.
 *
 * Buffers are physically contiguous (GEM DMA): with the DPU SysMMU in bypass
 * the DMA reads physical addresses.
 *
 * With the DT variant set the plane advertises an Arm AFBC modifier so the
 * compositor allocates its scanout surface compressed, and a flip toggles
 * IDMA_IN_CON.IDMA_AFBC_EN. Only the GF/VGF IDMA channels have the AFBC
 * decoder; S-Boot leaves this window (WIN3) on G0, which does not, so the
 * variant is off until the scanout is moved to GF.
 *
 * A second DT knob, "samsung,scanout-format", picks the IDMA input format:
 * absent or 8888 keeps XRGB8888, 565 makes the plane RGB565 (half the scanout
 * read bandwidth). The DECON dither block only ever reduces bit depth (a
 * panel-side down-dither), so it cannot hide the banding of 5/6-bit content;
 * RGB565 runs without it.
 *
 * DECON has no gamma table here and no colour matrix. The panel's own colour
 * engine can tint the picture, which is all that night light asks of a gamma
 * table. With "samsung,panel-white-point" in the DT the CRTC therefore has a
 * GAMMA_LUT; what it makes of white goes to the panel, through the panel's
 * backlight device. A table that bends in between is shown as a straight one.
 */

#include <linux/aperture.h>
#include <linux/backlight.h>
#include <linux/completion.h>
#include <linux/delay.h>
#include <linux/dma-mapping.h>
#include <linux/interrupt.h>
#include <linux/io.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/of_address.h>
#include <linux/of_platform.h>
#include <linux/platform_device.h>
#include <linux/pm_qos.h>
#include <linux/spinlock.h>

#include <drm/clients/drm_client_setup.h>
#include <drm/drm_atomic.h>
#include <drm/drm_atomic_helper.h>
#include <drm/drm_color_mgmt.h>
#include <drm/drm_connector.h>
#include <drm/drm_drv.h>
#include <drm/drm_fb_dma_helper.h>
#include <drm/drm_fbdev_dma.h>
#include <drm/drm_fourcc.h>
#include <drm/drm_framebuffer.h>
#include <drm/drm_gem_dma_helper.h>
#include <drm/drm_gem_framebuffer_helper.h>
#include <drm/drm_managed.h>
#include <drm/drm_modeset_helper.h>
#include <drm/drm_modes.h>
#include <drm/drm_print.h>
#include <drm/drm_probe_helper.h>
#include <drm/drm_simple_kms_helper.h>
#include <drm/drm_vblank.h>

/* DECON0 */
#define GLOBAL_CONTROL			0x0000
#define GLOBAL_CONTROL_RUN_STATUS	BIT(4)
#define INTERRUPT_ENABLE		0x0040
#define INT_EN				BIT(0)
#define FRAME_START_INT_EN		BIT(12)
#define INTERRUPT_PENDING		0x004c
#define FRAME_START_INT_PEND		BIT(12)
#define SHADOW_REG_UPDATE_REQ		0x0060
#define SHADOW_REG_UPDATE_REQ_GLOBAL	BIT(31)
#define SHADOW_REG_UPDATE_REQ_WINS	0xf

/* DPU DMA, IDMA channel G0 (WIN3; AFBC is GF/VGF only) */
#define IDMA_IN_CON			0x0008
#define IDMA_IMG_FORMAT(v)		((v) << 11)
#define IDMA_IMG_FORMAT_MASK		(0x1f << 11)
#define IDMA_IMG_FORMAT_XRGB8888	4
#define IDMA_IMG_FORMAT_RGB565		8
#define IDMA_AFBC_EN			BIT(7)
#define IDMA_SRC_SIZE			0x0010
#define IDMA_SRC_SIZE_H(v)		(((v) >> 16) & 0x3fff)
#define IDMA_SRC_SIZE_W(v)		((v) & 0x3fff)
#define IDMA_SRC_OFFSET			0x0014
#define IDMA_IMG_SIZE			0x0018
#define IDMA_IMG_W(v)			((v) & 0x1fff)
#define IDMA_IN_BASE_ADDR_Y		0x0040
#define IDMA_IN_BASE_ADDR_C		0x0044

#define SHADOW_UPDATE	(SHADOW_REG_UPDATE_REQ_GLOBAL | SHADOW_REG_UPDATE_REQ_WINS)

/* jackpotlte: start scanout left stopped by S-Boot */
#define HW_SW_TRIG_CONTROL		0x0070
#define HW_SW_TRIG_CONTROL_START	0x1281
/* regs-decon.h of dpu_7885 */
#define HW_TRIG_EN			BIT(0)
#define HW_TRIG_MASK_DECON		BIT(4)

/* no new vblank wanted for this long (three frames): the panel is on its own */
#define VBLANK_OFF_DELAY_MS		50
/* a frame at 60 Hz, sent */
#define FRAME_MS			17
/* entries of the gamma table that user space fills in; the last one counts */
#define DECON_GAMMA_SIZE		256

struct decon7885 {
	struct drm_device drm;
	struct drm_simple_display_pipe pipe;
	struct drm_connector connector;
	struct drm_display_mode mode;

	void __iomem *regs;
	void __iomem *idma;
	struct backlight_device *backlight;

	/*
	 * The bootloader's buffer. What it has drawn stays on the screen until
	 * the first mode set, so that the start screen does not go black in
	 * between; from the first time the CRTC goes off it is black, and shown then
	 */
	phys_addr_t boot_fb;
	bool boot_fb_black;

	/* AFBC scanout modifier from the DT, or DRM_FORMAT_MOD_LINEAR */
	u64 afbc_modifier;

	/*
	 * Slowest memory clock while the CRTC is on, asked for from the device
	 * that sets it ("samsung,mif-bus")
	 */
	struct dev_pm_qos_request mif_qos;
	bool has_mif_qos;
	u32 mif_khz;

	/* flip completion, sent at the frame start that latched it */
	struct drm_pending_vblank_event *event;	/* under drm.event_lock */
	bool event_vblank;	/* it holds a vblank reference */

	/* what the trigger is unmasked for */
	spinlock_t trig_lock;
	bool vblank_enabled;
	bool frame_due;		/* a picture the panel does not have yet */
	bool trig_on;
	struct completion latched;

	/* what the panel was last told to show for white */
	u8 white[3];
};

#define to_decon(d) container_of(d, struct decon7885, drm)

/* with trig_lock held; true asks for frames from the next TE pulse on */
static void decon_set_trigger(struct decon7885 *decon, bool on)
{
	u32 val;

	lockdep_assert_held(&decon->trig_lock);

	if (decon->trig_on == on)
		return;
	decon->trig_on = on;

	val = readl(decon->regs + HW_SW_TRIG_CONTROL);
	val &= ~(HW_TRIG_EN | HW_TRIG_MASK_DECON);
	val |= on ? HW_TRIG_EN : HW_TRIG_MASK_DECON;
	writel(val, decon->regs + HW_SW_TRIG_CONTROL);
}

static void decon_scanout(struct decon7885 *decon, dma_addr_t addr, u32 pitch,
			  u32 format, bool afbc)
{
	u32 w = decon->mode.hdisplay;
	u32 h = decon->mode.vdisplay;
	u32 bpp = format == DRM_FORMAT_RGB565 ? 2 : 4;
	u32 fmt = format == DRM_FORMAT_RGB565 ? IDMA_IMG_FORMAT_RGB565 :
						IDMA_IMG_FORMAT_XRGB8888;
	u32 sh = afbc ? ALIGN(h, 16) : h;
	u32 in_con;

	/*
	 * IDMA reads rows of SRC_SIZE width (the buffer pitch in pixels) and
	 * crops to IMG_SIZE (the visible width). Programming these lets G0
	 * scan out buffers whose pitch is not exactly hdisplay*bpp, which is
	 * every GPU/GBM buffer (Mesa aligns the linear stride to 64).
	 *
	 * With AFBC the "pitch" GBM reports is the AFBC row pitch, so pitch/bpp
	 * is the superblock-aligned width; the allocated height is rounded up
	 * to a superblock row. The decoder also needs the (equal) body base
	 * address and the enable bit.
	 */
	writel((sh << 16) | (pitch / bpp), decon->idma + IDMA_SRC_SIZE);
	writel((h << 16) | w, decon->idma + IDMA_IMG_SIZE);
	writel(0, decon->idma + IDMA_SRC_OFFSET);
	writel(lower_32_bits(addr), decon->idma + IDMA_IN_BASE_ADDR_Y);

	in_con = readl(decon->idma + IDMA_IN_CON);
	in_con &= ~IDMA_IMG_FORMAT_MASK;
	in_con |= IDMA_IMG_FORMAT(fmt);
	if (afbc) {
		writel(lower_32_bits(addr), decon->idma + IDMA_IN_BASE_ADDR_C);
		in_con |= IDMA_AFBC_EN;
	} else {
		in_con &= ~IDMA_AFBC_EN;
	}
	writel(in_con, decon->idma + IDMA_IN_CON);

	guard(spinlock_irqsave)(&decon->trig_lock);
	decon->frame_due = true;
	reinit_completion(&decon->latched);
	writel(SHADOW_UPDATE, decon->regs + SHADOW_REG_UPDATE_REQ);
	decon_set_trigger(decon, true);
}

static void decon_send_event(struct decon7885 *decon)
{
	struct drm_crtc *crtc = &decon->pipe.crtc;

	lockdep_assert_held(&decon->drm.event_lock);

	if (!decon->event)
		return;
	drm_crtc_send_vblank_event(crtc, decon->event);
	decon->event = NULL;
	if (decon->event_vblank)
		drm_crtc_vblank_put(crtc);
	decon->event_vblank = false;
}

static irqreturn_t decon_frame_start_irq(int irq, void *arg)
{
	struct decon7885 *decon = arg;
	struct drm_crtc *crtc = &decon->pipe.crtc;
	u32 pend = readl(decon->regs + INTERRUPT_PENDING);
	bool latched;

	if (!(pend & FRAME_START_INT_PEND))
		return IRQ_NONE;
	writel(FRAME_START_INT_PEND, decon->regs + INTERRUPT_PENDING);

	/* counts the frame, so that the event below carries its time */
	if (READ_ONCE(decon->vblank_enabled))
		drm_crtc_handle_vblank(crtc);

	/*
	 * event_lock is held over both looks at the hardware and at the event:
	 * decon_update() writes the picture and leaves its event under it too,
	 * so an event never meets the frame before its own.
	 *
	 * An update requested too late for this frame is latched by the next.
	 * The frame that has started goes out whole; masking stops the one
	 * after it.
	 */
	spin_lock(&decon->drm.event_lock);
	spin_lock(&decon->trig_lock);
	latched = !(readl(decon->regs + SHADOW_REG_UPDATE_REQ) & SHADOW_UPDATE);
	if (latched) {
		decon->frame_due = false;
		complete(&decon->latched);
	}
	if (!decon->frame_due && !decon->vblank_enabled)
		decon_set_trigger(decon, false);
	spin_unlock(&decon->trig_lock);

	if (latched)
		decon_send_event(decon);
	spin_unlock(&decon->drm.event_lock);

	return IRQ_HANDLED;
}

static enum drm_mode_status decon_mode_valid(struct drm_simple_display_pipe *pipe,
					     const struct drm_display_mode *mode)
{
	struct decon7885 *decon = to_decon(pipe->crtc.dev);

	return drm_mode_match(mode, &decon->mode, DRM_MODE_MATCH_TIMINGS) ?
	       MODE_OK : MODE_BAD;
}

static int decon_check(struct drm_simple_display_pipe *pipe,
		       struct drm_plane_state *plane_state,
		       struct drm_crtc_state *crtc_state)
{
	struct decon7885 *decon = to_decon(pipe->crtc.dev);
	struct drm_framebuffer *fb = plane_state->fb;

	/*
	 * G0 reads rows of the pitch (programmed into SRC_SIZE) and crops to
	 * the panel width, so any bpp-aligned pitch at least as wide as the
	 * panel works. Mesa's linear buffers are 64-aligned (1088 px for the
	 * 1080 panel); requiring pitch == hdisplay * bpp rejected them.
	 *
	 * An AFBC buffer's "pitch" is the AFBC row pitch, not a linear stride,
	 * so the linear check does not apply (the modifier itself is validated
	 * against the plane's list by the DRM core).
	 */
	if (fb && fb->modifier == DRM_FORMAT_MOD_LINEAR &&
	    fb->pitches[0] < decon->mode.hdisplay * fb->format->cpp[0])
		return -EINVAL;
	if (crtc_state->gamma_lut &&
	    drm_color_lut_size(crtc_state->gamma_lut) != DECON_GAMMA_SIZE)
		return -EINVAL;
	return 0;
}

/*
 * The panel hangs off the DSI host, whose driver may come up after this one.
 * The picture does not wait for it: without it the screen just stays lit.
 */
static struct backlight_device *decon_backlight(struct decon7885 *decon)
{
	if (!decon->backlight) {
		struct backlight_device *bl =
			devm_of_find_backlight(decon->drm.dev);

		if (!IS_ERR_OR_NULL(bl))
			decon->backlight = bl;
	}
	return decon->backlight;
}

/*
 * Nothing is sent as long as nobody has asked for another white, and then only
 * when it changes. The panel remembers it while it is dark. One that fails is
 * not asked again before the next change: the picture must not wait for it.
 */
static void decon_white_point(struct decon7885 *decon,
			      const struct drm_crtc_state *state)
{
	u8 white[3] = { 255, 255, 255 };

	if (!state->color_mgmt_changed && !drm_atomic_crtc_needs_modeset(state))
		return;

	if (state->gamma_lut) {
		/* its own size: decon_check() does not see a commit without a plane */
		const struct drm_color_lut *lut = state->gamma_lut->data;
		const struct drm_color_lut *top =
			&lut[drm_color_lut_size(state->gamma_lut) - 1];

		white[0] = drm_color_lut_extract(top->red, 8);
		white[1] = drm_color_lut_extract(top->green, 8);
		white[2] = drm_color_lut_extract(top->blue, 8);
	}
	if (!memcmp(decon->white, white, sizeof(white)) || !decon_backlight(decon))
		return;

	memcpy(decon->white, white, sizeof(white));
	backlight_set_white_point(decon->backlight, white);
}

static void decon_enable(struct drm_simple_display_pipe *pipe,
			 struct drm_crtc_state *crtc_state,
			 struct drm_plane_state *plane_state)
{
	static const struct drm_vblank_crtc_config config = {
		.offdelay_ms = VBLANK_OFF_DELAY_MS,
	};
	struct decon7885 *decon = to_decon(pipe->crtc.dev);

	if (decon->has_mif_qos)
		dev_pm_qos_update_request(&decon->mif_qos, decon->mif_khz);

	drm_crtc_vblank_on_config(&pipe->crtc, &config);
	/*
	 * The new picture waits in the registers since decon_update(); it goes
	 * out with the first TE pulse of the panel. Until then the panel shows
	 * the black frame it was left with.
	 */
	if (decon_backlight(decon))
		backlight_enable(decon->backlight);
}

static void decon_boot_fb_black(struct decon7885 *decon)
{
	size_t size = (size_t)decon->mode.hdisplay * 4 * decon->mode.vdisplay;
	void *fb;

	if (decon->boot_fb_black)
		return;
	fb = memremap(decon->boot_fb, size, MEMREMAP_WC);
	if (!fb)
		return;		/* the panel's backlight goes off all the same */
	memset(fb, 0, size);
	memunmap(fb);
	decon->boot_fb_black = true;
}

static void decon_disable(struct drm_simple_display_pipe *pipe)
{
	struct decon7885 *decon = to_decon(pipe->crtc.dev);

	decon_boot_fb_black(decon);

	/*
	 * The plane's buffer may go away, and the panel must not wake up with
	 * the last picture: send a black one and wait until it has arrived.
	 */
	decon_scanout(decon, decon->boot_fb, decon->mode.hdisplay * 4,
		      DRM_FORMAT_XRGB8888, false);
	if (!wait_for_completion_timeout(&decon->latched,
					 msecs_to_jiffies(3 * FRAME_MS)))
		drm_warn(&decon->drm, "no frame start, is the panel asleep?\n");
	msleep(FRAME_MS);

	drm_crtc_vblank_off(&pipe->crtc);
	scoped_guard(spinlock_irq, &decon->trig_lock) {
		decon->frame_due = false;
		decon_set_trigger(decon, false);
	}

	if (decon_backlight(decon))
		backlight_disable(decon->backlight);

	if (decon->has_mif_qos)
		dev_pm_qos_update_request(&decon->mif_qos, 0);
}

static void decon_update(struct drm_simple_display_pipe *pipe,
			 struct drm_plane_state *old_state)
{
	struct decon7885 *decon = to_decon(pipe->crtc.dev);
	struct drm_crtc *crtc = &pipe->crtc;
	struct drm_plane_state *state = pipe->plane.state;
	struct drm_pending_vblank_event *event = crtc->state->event;
	bool active = crtc->state->active;
	bool vblank = false;

	/* may sleep, and wait for the frame that is under way */
	if (active)
		decon_white_point(decon, crtc->state);

	/*
	 * Frames are counted while the event is out. Not possible when the
	 * screen is just being switched on: decon_enable() comes after this.
	 */
	if (event && active)
		vblank = !drm_crtc_vblank_get(crtc);

	spin_lock_irq(&decon->drm.event_lock);
	if (active && state->fb)
		decon_scanout(decon, drm_fb_dma_get_gem_addr(state->fb, state, 0),
			      state->fb->pitches[0], state->fb->format->format,
			      state->fb->modifier != DRM_FORMAT_MOD_LINEAR);

	if (event) {
		crtc->state->event = NULL;
		/* the one before, should its frame never have come */
		decon_send_event(decon);
		if (active) {
			decon->event = event;
			decon->event_vblank = vblank;
		} else {
			drm_crtc_send_vblank_event(crtc, event);
		}
	}
	spin_unlock_irq(&decon->drm.event_lock);
}

/* a vblank is the start of a frame here, so frames have to flow for it */
static int decon_enable_vblank(struct drm_simple_display_pipe *pipe)
{
	struct decon7885 *decon = to_decon(pipe->crtc.dev);

	guard(spinlock_irqsave)(&decon->trig_lock);
	decon->vblank_enabled = true;
	decon_set_trigger(decon, true);

	return 0;
}

static void decon_disable_vblank(struct drm_simple_display_pipe *pipe)
{
	struct decon7885 *decon = to_decon(pipe->crtc.dev);

	guard(spinlock_irqsave)(&decon->trig_lock);
	decon->vblank_enabled = false;
	if (!decon->frame_due)
		decon_set_trigger(decon, false);
}

static const struct drm_simple_display_pipe_funcs decon_pipe_funcs = {
	.mode_valid = decon_mode_valid,
	.check = decon_check,
	.enable = decon_enable,
	.disable = decon_disable,
	.update = decon_update,
	.enable_vblank = decon_enable_vblank,
	.disable_vblank = decon_disable_vblank,
};

static int decon_get_modes(struct drm_connector *connector)
{
	struct decon7885 *decon = to_decon(connector->dev);

	return drm_connector_helper_get_modes_fixed(connector, &decon->mode);
}

static const struct drm_connector_helper_funcs decon_connector_helper_funcs = {
	.get_modes = decon_get_modes,
};

static const struct drm_connector_funcs decon_connector_funcs = {
	.reset = drm_atomic_helper_connector_reset,
	.fill_modes = drm_helper_probe_single_connector_modes,
	.atomic_duplicate_state = drm_atomic_helper_connector_duplicate_state,
	.atomic_destroy_state = drm_atomic_helper_connector_destroy_state,
};

static const struct drm_mode_config_funcs decon_mode_config_funcs = {
	/* writes to the buffer on screen have to be announced, see above */
	.fb_create = drm_gem_fb_create_with_dirty,
	.atomic_check = drm_atomic_helper_check,
	.atomic_commit = drm_atomic_helper_commit,
};

static const u32 decon_formats[] = {
	DRM_FORMAT_XRGB8888,
};

static const u32 decon_formats_565[] = {
	DRM_FORMAT_RGB565,
};

/*
 * The AFBC scanout variant comes from the DT ("samsung,afbc-variant"): absent
 * or 0 stays linear, 1..4 pick an Arm AFBC modifier. The IDMA has no register
 * describing the layout, so which variant it accepts has to be confirmed on
 * the panel; panfrost on the G71 (Bifrost v6) can produce all of these. This
 * only decodes on the GF/VGF channels, not the G0 this window uses.
 */
static u64 decon_afbc_modifier(u32 variant)
{
	switch (variant) {
	case 1:
		return DRM_FORMAT_MOD_ARM_AFBC(AFBC_FORMAT_MOD_BLOCK_SIZE_16x16 |
					       AFBC_FORMAT_MOD_SPARSE);
	case 2:
		return DRM_FORMAT_MOD_ARM_AFBC(AFBC_FORMAT_MOD_BLOCK_SIZE_16x16 |
					       AFBC_FORMAT_MOD_SPARSE |
					       AFBC_FORMAT_MOD_SPLIT);
	case 3:
		return DRM_FORMAT_MOD_ARM_AFBC(AFBC_FORMAT_MOD_BLOCK_SIZE_16x16 |
					       AFBC_FORMAT_MOD_SPARSE |
					       AFBC_FORMAT_MOD_YTR);
	case 4:
		return DRM_FORMAT_MOD_ARM_AFBC(AFBC_FORMAT_MOD_BLOCK_SIZE_32x8 |
					       AFBC_FORMAT_MOD_SPARSE);
	default:
		return DRM_FORMAT_MOD_LINEAR;
	}
}

DEFINE_DRM_GEM_DMA_FOPS(decon_fops);

static const struct drm_driver decon_driver = {
	.driver_features = DRIVER_MODESET | DRIVER_GEM | DRIVER_ATOMIC,
	.name = "exynos7885-decon",
	.desc = "Exynos 7885 DECON (bootloader setup)",
	.major = 1,
	.minor = 0,
	.fops = &decon_fops,
	DRM_GEM_DMA_DRIVER_OPS,
	DRM_FBDEV_DMA_DRIVER_OPS,
};

/* nominal timings around the bootloader's active area; the panel runs at 60 Hz */
static void decon_init_mode(struct decon7885 *decon, u32 width, u32 height)
{
	struct drm_display_mode *mode = &decon->mode;
	struct device_node *np = decon->drm.dev->of_node;
	u32 mm;

	mode->hdisplay = width;
	mode->hsync_start = width + 40;
	mode->hsync_end = width + 50;
	mode->htotal = width + 100;
	mode->vdisplay = height;
	mode->vsync_start = height + 8;
	mode->vsync_end = height + 10;
	mode->vtotal = height + 20;
	mode->clock = mode->htotal * mode->vtotal * 60 / 1000;
	mode->type = DRM_MODE_TYPE_DRIVER | DRM_MODE_TYPE_PREFERRED;
	if (!of_property_read_u32(np, "width-mm", &mm))
		mode->width_mm = mm;
	if (!of_property_read_u32(np, "height-mm", &mm))
		mode->height_mm = mm;
	drm_mode_set_name(mode);
}

/*
 * Moving pictures on this SoC are limited by the DRAM, whose clock now follows
 * its users (exynos7885-bus.c). The scan-out is one that cannot wait: it gets a
 * floor for as long as the screen is on.
 */
static void decon_remove_qos(void *data)
{
	struct decon7885 *decon = data;

	dev_pm_qos_remove_request(&decon->mif_qos);
}

static int decon_add_qos(struct decon7885 *decon)
{
	struct device *dev = decon->drm.dev;
	struct platform_device *bus;
	struct device_node *np;
	int ret;

	np = of_parse_phandle(dev->of_node, "samsung,mif-bus", 0);
	if (!np)
		return 0;
	bus = of_find_device_by_node(np);
	of_node_put(np);
	if (!bus)
		return -EPROBE_DEFER;
	of_property_read_u32(dev->of_node, "samsung,mif-khz", &decon->mif_khz);

	ret = dev_pm_qos_add_request(&bus->dev, &decon->mif_qos,
				     DEV_PM_QOS_MIN_FREQUENCY, decon->mif_khz);
	put_device(&bus->dev);
	if (ret < 0)
		return ret;
	decon->has_mif_qos = true;

	return devm_add_action_or_reset(dev, decon_remove_qos, decon);
}

static int decon_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	struct decon7885 *decon;
	struct drm_device *drm;
	struct device_node *fb_np;
	struct resource fb_res;
	const u64 *modifiers = NULL;
	u64 afbc_mods[3];
	const u32 *formats = decon_formats;
	unsigned int num_formats = ARRAY_SIZE(decon_formats);
	u32 size, afbc_variant = 0, scanout_format = 0;
	int irq, ret;

	decon = devm_drm_dev_alloc(dev, &decon_driver, struct decon7885, drm);
	if (IS_ERR(decon))
		return PTR_ERR(decon);
	drm = &decon->drm;
	spin_lock_init(&decon->trig_lock);
	init_completion(&decon->latched);
	memset(decon->white, 255, sizeof(decon->white));

	decon->regs = devm_platform_ioremap_resource_byname(pdev, "decon");
	if (IS_ERR(decon->regs))
		return PTR_ERR(decon->regs);
	decon->idma = devm_platform_ioremap_resource_byname(pdev, "idma");
	if (IS_ERR(decon->idma))
		return PTR_ERR(decon->idma);

	/*
	 * jackpotlte: S-Boot configures DECON0/DSIM but leaves the output
	 * stopped; the panel keeps its own GRAM image until scanout starts.
	 */
	writel(HW_SW_TRIG_CONTROL_START, decon->regs + HW_SW_TRIG_CONTROL);
	decon->trig_on = true;
	udelay(100);

	if (!(readl(decon->regs + GLOBAL_CONTROL) & GLOBAL_CONTROL_RUN_STATUS))
		return dev_err_probe(dev, -ENODEV, "DECON is not running\n");
	size = readl(decon->idma + IDMA_SRC_SIZE);
	if (!IDMA_SRC_SIZE_W(size) || !IDMA_SRC_SIZE_H(size))
		return dev_err_probe(dev, -ENODEV, "no scanout size: %#x\n", size);
	decon_init_mode(decon, IDMA_SRC_SIZE_W(size), IDMA_SRC_SIZE_H(size));

	fb_np = of_parse_phandle(dev->of_node, "memory-region", 0);
	if (!fb_np)
		return dev_err_probe(dev, -EINVAL, "no memory-region\n");
	ret = of_address_to_resource(fb_np, 0, &fb_res);
	of_node_put(fb_np);
	if (ret)
		return ret;
	decon->boot_fb = fb_res.start;

	ret = decon_add_qos(decon);
	if (ret)
		return dev_err_probe(dev, ret, "no memory clock floor\n");

	ret = dma_set_mask_and_coherent(dev, DMA_BIT_MASK(32));
	if (ret)
		return ret;

	/* take the screen over from simplefb; the picture in the old buffer stays */
	ret = aperture_remove_conflicting_devices(fb_res.start,
						  resource_size(&fb_res),
						  decon_driver.name);
	if (ret)
		return ret;
	if (resource_size(&fb_res) < (resource_size_t)decon->mode.hdisplay * 4 * decon->mode.vdisplay)
		return dev_err_probe(dev, -EINVAL, "memory-region is too small for the screen\n");

	ret = drmm_mode_config_init(drm);
	if (ret)
		return ret;
	/* a rotated desktop needs framebuffers of the transposed size */
	drm->mode_config.max_width = max(decon->mode.hdisplay, decon->mode.vdisplay);
	drm->mode_config.max_height = drm->mode_config.max_width;
	drm->mode_config.preferred_depth = 24;
	drm->mode_config.funcs = &decon_mode_config_funcs;

	ret = drmm_connector_init(drm, &decon->connector, &decon_connector_funcs,
				  DRM_MODE_CONNECTOR_DSI, NULL);
	if (ret)
		return ret;
	drm_connector_helper_add(&decon->connector, &decon_connector_helper_funcs);

	/*
	 * The plane exposes one format: RGB565 halves the scanout read
	 * bandwidth, XRGB8888 is the bootloader's untouched default.
	 */
	if (!of_property_read_u32(dev->of_node, "samsung,scanout-format",
				  &scanout_format) && scanout_format == 565) {
		formats = decon_formats_565;
		num_formats = ARRAY_SIZE(decon_formats_565);
		dev_info(dev, "RGB565 scanout (IDMA format %u)\n",
			 IDMA_IMG_FORMAT_RGB565);
	}

	of_property_read_u32(dev->of_node, "samsung,afbc-variant", &afbc_variant);
	decon->afbc_modifier = decon_afbc_modifier(afbc_variant);
	if (decon->afbc_modifier != DRM_FORMAT_MOD_LINEAR) {
		afbc_mods[0] = decon->afbc_modifier;
		afbc_mods[1] = DRM_FORMAT_MOD_LINEAR;
		afbc_mods[2] = DRM_FORMAT_MOD_INVALID;
		modifiers = afbc_mods;
		dev_info(dev, "AFBC scanout: modifier 0x%016llx\n",
			 decon->afbc_modifier);
	}

	ret = drm_simple_display_pipe_init(drm, &decon->pipe, &decon_pipe_funcs,
					   formats, num_formats,
					   modifiers, &decon->connector);
	if (ret)
		return ret;

	if (of_property_read_bool(dev->of_node, "samsung,panel-white-point"))
		drm_crtc_enable_color_mgmt(&decon->pipe.crtc, 0, false,
					   DECON_GAMMA_SIZE);

	ret = drm_vblank_init(drm, 1);
	if (ret)
		return ret;
	drm_mode_config_reset(drm);

	irq = platform_get_irq_byname(pdev, "frame-start");
	if (irq < 0)
		return irq;
	writel(FRAME_START_INT_PEND, decon->regs + INTERRUPT_PENDING);
	writel(readl(decon->regs + INTERRUPT_ENABLE) | INT_EN | FRAME_START_INT_EN,
	       decon->regs + INTERRUPT_ENABLE);
	ret = devm_request_irq(dev, irq, decon_frame_start_irq, 0,
			       dev_name(dev), decon);
	if (ret)
		return ret;

	platform_set_drvdata(pdev, drm);
	ret = drm_dev_register(drm, 0);
	if (ret)
		return ret;

	drm_client_setup(drm, NULL);
	return 0;
}

static void decon_remove(struct platform_device *pdev)
{
	struct drm_device *drm = platform_get_drvdata(pdev);

	drm_dev_unplug(drm);
	drm_atomic_helper_shutdown(drm);
}

static void decon_shutdown(struct platform_device *pdev)
{
	drm_atomic_helper_shutdown(platform_get_drvdata(pdev));
}

/* panel asleep, trigger masked: nothing here takes power or raises interrupts */
static int decon_suspend(struct device *dev)
{
	return drm_mode_config_helper_suspend(dev_get_drvdata(dev));
}

static int decon_resume(struct device *dev)
{
	return drm_mode_config_helper_resume(dev_get_drvdata(dev));
}

static DEFINE_SIMPLE_DEV_PM_OPS(decon_pm_ops, decon_suspend, decon_resume);

static const struct of_device_id decon_of_match[] = {
	{ .compatible = "samsung,exynos7885-decon" },
	{ }
};
MODULE_DEVICE_TABLE(of, decon_of_match);

static struct platform_driver decon_platform_driver = {
	.driver = {
		.name = "exynos7885-decon",
		.of_match_table = decon_of_match,
		.pm = pm_sleep_ptr(&decon_pm_ops),
	},
	.probe = decon_probe,
	.remove = decon_remove,
	.shutdown = decon_shutdown,
};
module_platform_driver(decon_platform_driver);

MODULE_DESCRIPTION("Exynos 7885 DECON KMS on the bootloader's display setup");
MODULE_LICENSE("GPL");
