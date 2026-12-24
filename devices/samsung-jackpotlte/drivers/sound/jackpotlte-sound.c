// SPDX-License-Identifier: GPL-2.0
/*
 * Sound card of the Samsung Galaxy A8 (2018), SM-A530F.
 *
 * Everything goes through the ABOX DSP. Front ends (the PCM devices):
 *
 *   hw:0,0  RDMA0  playback
 *   hw:0,1  WDMA1  capture
 *   hw:0,2  RDMA4  call, what the modem says   ("baseband_link" 4 and
 *   hw:0,3  WDMA2  call, what the modem hears   "baseband_capture_link" 10
 *                                               in Samsung's mixer_paths.xml)
 *   hw:0,4  RDMA6  call over Bluetooth, from the headset
 *   hw:0,5  WDMA0  call over Bluetooth, to the headset
 *
 * The last four carry no samples to or from Linux: the modem's voice software
 * on the DSP and the Bluetooth core feed them. They have to run for as long as a call
 * lasts, so that the DSP keeps their paths and its clock up.
 *
 * Back ends: UAIF3 to the TFA9872 speaker amplifier and UAIF0 to the COD3035X
 * codec (earpiece, headphones, all microphones). ABOX is the I2S clock
 * provider on both. Which way the sound goes is set with ALSA controls: the
 * UCM profiles in devices/samsung-jackpotlte/ucm know the routes.
 */
#include <linux/input-event-codes.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/platform_device.h>
#include <sound/jack.h>
#include <sound/pcm_params.h>
#include <sound/samsung/abox.h>
#include <sound/soc.h>

struct jackpotlte {
	struct snd_soc_card card;
	struct snd_soc_jack jack;
};

static const struct snd_soc_dapm_widget jackpotlte_widgets[] = {
	SND_SOC_DAPM_SPK("Speaker", NULL),
	SND_SOC_DAPM_SPK("Earpiece", NULL),
	SND_SOC_DAPM_HP("Headphone", NULL),
	SND_SOC_DAPM_MIC("Built-in Mic", NULL),
	SND_SOC_DAPM_MIC("Sub Mic", NULL),
	SND_SOC_DAPM_MIC("Headset Mic", NULL),
};

static const struct snd_soc_dapm_route jackpotlte_routes[] = {
	{ "Speaker", NULL, "Spk OUT" },

	{ "Earpiece", NULL, "EPOUTN" },
	{ "Headphone", NULL, "HPOUTLN" },

	/*
	 * The A8 microphones are digital: DMIC1/DMIC2 on IN1L/IN2L carry no
	 * codec bias (downstream mic-bias-mode is <0 0 2 0>).  Only the
	 * headset microphone on MIC3 is analog and uses MICBIAS2.
	 */
	{ "IN1L", NULL, "Built-in Mic" },
	{ "IN2L", NULL, "Sub Mic" },
	{ "IN3L", NULL, "Headset Mic" },
	{ "MIC3_PGA", NULL, "MICBIAS2" },
};

static struct snd_soc_jack_pin jackpotlte_jack_pins[] = {
	{ .pin = "Headphone", .mask = SND_JACK_HEADPHONE },
	{ .pin = "Headset Mic", .mask = SND_JACK_MICROPHONE },
};

/*
 * The DSP resamples and mixes, but its firmware crashes on formats it is not
 * used to when a sound server tries them one after the other. This is the one
 * Samsung's audio HAL uses.
 */
static int jackpotlte_startup(struct snd_pcm_substream *substream)
{
	struct snd_pcm_runtime *runtime = substream->runtime;

	return snd_pcm_hw_constraint_mask64(runtime, SNDRV_PCM_HW_PARAM_FORMAT,
					    SNDRV_PCM_FMTBIT_S16_LE) ?:
	       snd_pcm_hw_constraint_single(runtime, SNDRV_PCM_HW_PARAM_RATE,
					    48000) ?:
	       snd_pcm_hw_constraint_single(runtime, SNDRV_PCM_HW_PARAM_CHANNELS, 2);
}

static const struct snd_soc_ops jackpotlte_front_end_ops = {
	.startup = jackpotlte_startup,
};

/* the codec is there: headset jack */
static int jackpotlte_codec_init(struct snd_soc_pcm_runtime *rtd)
{
	struct jackpotlte *priv = snd_soc_card_get_drvdata(rtd->card);
	int ret;

	ret = snd_soc_card_jack_new_pins(rtd->card, "Headset Jack",
					 SND_JACK_HEADSET | SND_JACK_BTN_0 |
					 SND_JACK_BTN_1 | SND_JACK_BTN_2 | SND_JACK_BTN_3,
					 &priv->jack, jackpotlte_jack_pins,
					 ARRAY_SIZE(jackpotlte_jack_pins));
	if (ret)
		return ret;
	/* the zones of "but-zones-list" in Samsung's device tree, in order */
	snd_jack_set_key(priv->jack.jack, SND_JACK_BTN_0, KEY_PLAYPAUSE);
	snd_jack_set_key(priv->jack.jack, SND_JACK_BTN_1, KEY_VOICECOMMAND);
	snd_jack_set_key(priv->jack.jack, SND_JACK_BTN_2, KEY_VOLUMEUP);
	snd_jack_set_key(priv->jack.jack, SND_JACK_BTN_3, KEY_VOLUMEDOWN);

	ret = snd_soc_component_set_jack(snd_soc_rtd_to_codec(rtd, 0)->component,
					 &priv->jack, NULL);
	if (ret)
		dev_warn(rtd->card->dev, "no headset detection: %d\n", ret);
	return 0;
}

/* a DPCM front end: an ABOX DMA DAI with its DMA platform */
static int jackpotlte_front_end(struct device *dev, struct snd_soc_dai_link *link,
				const char *name, const char *prop, int index,
				bool capture)
{
	struct snd_soc_dai_link_component *cpu, *platform;
	struct device_node *platform_np;

	platform_np = of_parse_phandle(dev->of_node, prop, index);
	if (!platform_np)
		return dev_err_probe(dev, -EINVAL, "no %s %d\n", prop, index);

	cpu = devm_kzalloc(dev, sizeof(*cpu), GFP_KERNEL);
	platform = devm_kzalloc(dev, sizeof(*platform), GFP_KERNEL);
	if (!cpu || !platform)
		return -ENOMEM;
	cpu->dai_name = name;
	platform->of_node = platform_np;

	link->name = name;
	link->stream_name = name;
	link->cpus = cpu;
	link->num_cpus = 1;
	link->codecs = &snd_soc_dummy_dlc;
	link->num_codecs = 1;
	link->platforms = platform;
	link->num_platforms = 1;
	link->dynamic = 1;
	/*
	 * No ignore_suspend here either: with the back end suspended under a
	 * front end that thinks it is still running, sound came back garbled.
	 * ALSA stops the stream, the DSP stays up, and PipeWire starts the
	 * stream again (-ESTRPIPE, then prepare) after the resume.
	 */
	link->ops = &jackpotlte_front_end_ops;
	if (capture) {
		link->capture_only = 1;
		link->trigger[SNDRV_PCM_STREAM_CAPTURE] = SND_SOC_DPCM_TRIGGER_POST;
	} else {
		link->playback_only = 1;
		link->trigger[SNDRV_PCM_STREAM_PLAYBACK] = SND_SOC_DPCM_TRIGGER_POST;
	}
	return 0;
}

/* a DPCM back end: an ABOX UAIF, I2S with ABOX as clock provider */
static int jackpotlte_back_end(struct device *dev, struct snd_soc_dai_link *link,
			       const char *name, struct snd_soc_dai_link_component *codecs,
			       int num_codecs)
{
	struct snd_soc_dai_link_component *cpu;

	cpu = devm_kzalloc(dev, sizeof(*cpu), GFP_KERNEL);
	if (!cpu)
		return -ENOMEM;
	cpu->dai_name = name;

	link->name = name;
	link->stream_name = name;
	link->cpus = cpu;
	link->num_cpus = 1;
	link->codecs = codecs;
	link->num_codecs = num_codecs;
	link->no_pcm = 1;
	/*
	 * Do not ignore system suspend: the amp/codec have to power down with
	 * the DSP.  With ignore_suspend the TFA stays enabled while the ABOX
	 * stops its I2S clocks, and it buzzes on the next resume (s2idle).
	 */
	link->ignore_pmdown_time = 1;
	link->dai_fmt = SND_SOC_DAIFMT_I2S | SND_SOC_DAIFMT_NB_NF |
			SND_SOC_DAIFMT_CBC_CFC;
	link->be_hw_params_fixup = abox_hw_params_fixup_helper;
	return 0;
}

static int jackpotlte_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	struct device_node *np = dev->of_node;
	struct snd_soc_dai_link_component *amps, *codec;
	struct snd_soc_dai_link *links;
	struct snd_soc_card *card;
	struct jackpotlte *priv;
	int i, n_amps, n = 0, ret;

	priv = devm_kzalloc(dev, sizeof(*priv), GFP_KERNEL);
	links = devm_kcalloc(dev, 8, sizeof(*links), GFP_KERNEL);
	codec = devm_kzalloc(dev, sizeof(*codec), GFP_KERNEL);
	if (!priv || !links || !codec)
		return -ENOMEM;
	card = &priv->card;

	n_amps = of_count_phandle_with_args(np, "samsung,speaker-amps", NULL);
	if (n_amps <= 0)
		return dev_err_probe(dev, -EINVAL, "no samsung,speaker-amps\n");
	amps = devm_kcalloc(dev, n_amps, sizeof(*amps), GFP_KERNEL);
	if (!amps)
		return -ENOMEM;
	for (i = 0; i < n_amps; i++) {
		amps[i].of_node = of_parse_phandle(np, "samsung,speaker-amps", i);
		amps[i].dai_name = "tfa98xx-hifi";
	}

	codec->of_node = of_parse_phandle(np, "samsung,codec", 0);
	if (!codec->of_node)
		return dev_err_probe(dev, -EINVAL, "no samsung,codec\n");
	codec->dai_name = "cod3035x-aif";

	/* front ends first: their link index is the PCM device number */
	ret = jackpotlte_front_end(dev, &links[n++], "RDMA0", "samsung,abox-rdma", 0, false) ?:
	      jackpotlte_front_end(dev, &links[n++], "WDMA1", "samsung,abox-wdma", 0, true) ?:
	      jackpotlte_front_end(dev, &links[n++], "RDMA4", "samsung,abox-rdma", 1, false) ?:
	      jackpotlte_front_end(dev, &links[n++], "WDMA2", "samsung,abox-wdma", 1, true) ?:
	      jackpotlte_front_end(dev, &links[n++], "RDMA6", "samsung,abox-rdma", 2, false) ?:
	      jackpotlte_front_end(dev, &links[n++], "WDMA0", "samsung,abox-wdma", 2, true) ?:
	      jackpotlte_back_end(dev, &links[n++], "UAIF3", amps, n_amps) ?:
	      jackpotlte_back_end(dev, &links[n++], "UAIF0", codec, 1);
	if (ret)
		return ret;
	/* the amplifier only plays */
	links[n - 2].playback_only = 1;
	links[n - 1].init = jackpotlte_codec_init;

	card->dev = dev;
	card->owner = THIS_MODULE;
	card->name = "SM-A530F";
	/* ucm2/conf.d/<driver>/<driver>.conf */
	card->driver_name = "jackpotlte";
	card->dai_link = links;
	card->num_links = n;
	card->dapm_widgets = jackpotlte_widgets;
	card->num_dapm_widgets = ARRAY_SIZE(jackpotlte_widgets);
	card->dapm_routes = jackpotlte_routes;
	card->num_dapm_routes = ARRAY_SIZE(jackpotlte_routes);
	snd_soc_card_set_drvdata(card, priv);

	return devm_snd_soc_register_card(dev, card);
}

static const struct of_device_id jackpotlte_of_match[] = {
	{ .compatible = "samsung,jackpotlte-sound" },
	{ }
};
MODULE_DEVICE_TABLE(of, jackpotlte_of_match);

static struct platform_driver jackpotlte_driver = {
	.probe = jackpotlte_probe,
	.driver = {
		.name = "jackpotlte-sound",
		.of_match_table = jackpotlte_of_match,
		.pm = &snd_soc_pm_ops,
	},
};
module_platform_driver(jackpotlte_driver);

MODULE_DESCRIPTION("Samsung Galaxy A8 (2018) sound card");
MODULE_LICENSE("GPL");
