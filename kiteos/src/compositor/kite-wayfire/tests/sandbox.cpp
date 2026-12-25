// Who is in a sandbox, and what it is not shown (kite-sandbox.hpp).
#include "kite-sandbox.hpp"

#include <cstdio>
#include <filesystem>

static int bad = 0;

static void check(const std::string& what, bool got, bool wanted)
{
    if (got != wanted)
    {
        std::printf("FAIL %s: %d\n", what.c_str(), got);
        bad++;
    }
}

static void write(const std::filesystem::path& path, const std::string& text)
{
    std::filesystem::create_directories(path.parent_path());
    std::ofstream(path) << text;
}

int main()
{
    for (auto name : {"zwlr_layer_shell_v1", "zwlr_screencopy_manager_v1", "zwlr_data_control_manager_v1",
        "zwlr_virtual_pointer_manager_v1", "zwlr_foreign_toplevel_manager_v1", "zwp_virtual_keyboard_manager_v1",
        "zwp_input_method_v1", "zwp_input_method_manager_v2", "zwp_input_panel_v1", "ext_session_lock_manager_v1",
        "ext_data_control_manager_v1", "zwf_shell_manager_v2"})
    {
        check(name, kite::for_the_session(name), true);
    }

    for (auto name : {"wl_compositor", "wl_subcompositor", "wl_shm", "wl_seat", "wl_output", "wl_data_device_manager", "xdg_wm_base",
        "zwp_text_input_manager_v3", "zwp_text_input_manager_v1", "wp_viewporter", "zwp_linux_dmabuf_v1", "gtk_shell1",
        "zwp_idle_inhibit_manager_v1", "xdg_activation_v1", "zxdg_exporter_v2", "zwp_primary_selection_device_manager_v1",
        "kite_motion_manager_v1", "wl_drm"})
    {
        check(name, kite::for_the_session(name), false);
    }

    const auto proc = std::filesystem::temp_directory_path() / ("kite-sandbox-" + std::to_string(getpid()));
    const std::string slice = "0::/user.slice/user-1000.slice/user@1000.service/";
    write(proc / "10/cgroup", slice + "app.slice/app-flatpak-org.example.App-10.scope\n");
    write(proc / "11/cgroup", slice + "app.slice/app-org.example.App-11.scope\n");
    write(proc / "11/root/.flatpak-info", "[Application]\n");
    write(proc / "12/cgroup", slice + "app.slice/app-kite-files-12.scope\n");
    write(proc / "13/cgroup", slice + "session.slice/kite-shell.service\n");
    check("by its scope", kite::in_a_sandbox(10, proc), true);
    check("by Flatpak's file", kite::in_a_sandbox(11, proc), true);
    check("a package's program", kite::in_a_sandbox(12, proc), false);
    check("the shell", kite::in_a_sandbox(13, proc), false);
    check("gone already", kite::in_a_sandbox(14, proc), true);
    check("nobody knows", kite::in_a_sandbox(0, proc), false);
    check("this very program", kite::in_a_sandbox(getpid()), false);

    write(proc / "20/stat", "20 (a) b) S 19 20 20 0\n");
    write(proc / "19/stat", "19 (sh) S 12 19 19 0\n");
    write(proc / "12/stat", "12 (term) S 1 12 12 0\n");
    check("a child's child", kite::descends(20, 12, proc), true);
    check("itself", kite::descends(12, 12, proc), true);
    check("not the other way", kite::descends(12, 20, proc), false);
    check("a stranger", kite::descends(12, 19, proc), false);
    std::filesystem::remove_all(proc);
    std::printf(bad ? "sandbox: %d wrong\n" : "sandbox: all right\n", bad);
    return bad ? 1 : 0;
}
