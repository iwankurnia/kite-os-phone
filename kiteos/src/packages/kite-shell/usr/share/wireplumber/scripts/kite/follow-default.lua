-- KiteOS: apps that open "the default output" by its name follow it.
--
-- Some apps (scrcpy, which carries the phone's sound; SDL games) open the
-- default output by naming it, which pins the stream to that device.
-- WirePlumber then marks such a stream "follow the default" (what
-- PulseAudio did), but only when the device the stream is linked to is the
-- default one. KiteOS puts a smart filter in front of the outputs (Speaker
-- enhancement, Headphone correction), so the stream is linked to the
-- filter, the check never matches, and the app's sound stays behind when
-- the output changes (the phone stayed on the earbuds after switching to
-- the speaker, 2026-12-10).
--
-- This hook makes the same check against the real default output, before
-- the stream's target is looked up: when the device the app named is the
-- default, the stream gets the same "-1" target WirePlumber gives it
-- (target.node in the default metadata), so it follows from then on. Left
-- alone: a stream someone moved (it has a target in the metadata already),
-- filters (node.link-group), and streams that ask not to be moved.
--
-- Costs nothing while idle: it runs only when WirePlumber links a stream.

lutils = require ("linking-utils")
cutils = require ("common-utils")
log = Log.open_topic ("s-linking")

SimpleEventHook {
  name = "linking/kite-follow-default",
  before = "linking/find-defined-target",
  interests = {
    EventInterest {
      Constraint { "event.type", "=", "select-target" },
    },
  },
  execute = function (event)
    if not Settings.get_boolean ("linking.follow-default-target") then
      return
    end
    local _, _, si, si_props = lutils:unwrap_select_target_event (event)

    local wanted = si_props ["target.object"] or si_props ["node.target"]
    if wanted == nil or wanted == "-1" or si_props ["media.type"] ~= "Audio" or
        si_props ["node.link-group"] ~= nil or
        cutils.parseBool (si_props ["node.dont-reconnect"]) or
        cutils.parseBool (si_props ["node.dont-move"]) then
      return
    end

    local metadata = cutils.get_default_metadata_object ()
    if metadata == nil then
      return
    end
    local id = si_props ["node.id"]
    if metadata:find (id, "target.object") ~= nil or metadata:find (id, "target.node") ~= nil then
      return                                   -- moved on purpose, or already following
    end

    local default = lutils.findDefaultLinkable (si)
    if default == nil then
      return
    end
    local p = default.properties
    if wanted == p ["node.name"] or wanted == p ["object.serial"] or
        wanted == p ["node.id"] or wanted == p ["object.path"] then
      metadata:set (tonumber (id), "target.node", "Spa:Id", "-1")
      log:info (si, "... named the default output: follows it from now on (KiteOS)")
    end
  end
}:register ()
