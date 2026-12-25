"""A microphone that is not there: Sound Recorder hears a swelling tone."""
from kiteapps import recorderdata

real = recorderdata.pipeline_description


def pipeline_description(fmt, quality, path, device="", source=None):
    return real(fmt, quality, path, device, source or "audiotestsrc is-live=true wave=pink-noise volume=0.2")


recorderdata.pipeline_description = pipeline_description
