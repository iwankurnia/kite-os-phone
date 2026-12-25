// What a program in a sandbox (a Flatpak) is not shown of the compositor.
//
// Every Wayland client may use every protocol there is. For KiteOS's own
// programs, and for what a person installs as a package, that is as it should
// be: such a program could change the shell's files just as well. A sandbox is a
// promise that it cannot, and these protocols would break it: with them a
// Flatpak could lie over everything (the shade, the question that asks for its
// permission, Home), copy the screen, read the clipboard while it is in the
// background, type into other apps, read what is typed as the keyboard's
// input method, or put up a lock screen of its own and ask for the PIN.
//
// Portals do what of this an app may do, and ask; they are not in the sandbox.
//
// Decided once for each connection, as it is made. A process that has gone by
// then counts as one from a sandbox: it can only have handed its connection on.
#pragma once

#include <cerrno>
#include <cstdlib>
#include <fstream>
#include <map>
#include <set>
#include <sstream>
#include <string>
#include <sys/types.h>
#include <unistd.h>

namespace kite
{
/** For the shell, the lock screen, the keyboard and the portals alone. */
inline bool for_the_session(const std::string& interface)
{
    for (const std::string start : {
        "zwlr_",                    // layer shell, copies of the screen, the clipboard's back door, virtual mouse, outputs
        "zwf_",                     // Wayfire's own shell protocol
        "ext_session_lock_",
        "ext_data_control_",
        "ext_image_copy_",
        "ext_image_capture_",
        "ext_output_image_",
        "ext_foreign_toplevel_",
        "ext_transient_seat_",
        "zwp_virtual_keyboard_",
        "zwp_input_method_",
        "zwp_input_panel_",
    })
    {
        if (interface.rfind(start, 0) == 0)
        {
            return true;
        }
    }

    return false;
}

/** True for a process in a sandbox. PROC is another folder in the tests. */
inline bool in_a_sandbox(pid_t pid, const std::string& proc = "/proc")
{
    if (pid <= 0)
    {
        return false; // the system does not say (it does for every program of this session)
    }

    const std::string at = proc + "/" + std::to_string(pid);
    std::ifstream file(at + "/cgroup");
    if (!file)
    {
        return true; // gone already
    }

    std::stringstream cgroup;
    cgroup << file.rdbuf();
    if (cgroup.str().find("/app-flatpak-") != std::string::npos)
    {
        return true;
    }

    // Flatpak puts this file into each sandbox, where nothing can take it away;
    // the portals know an app by it in the same way.
    if (access((at + "/root/.flatpak-info").c_str(), F_OK) == 0)
    {
        return true;
    }

    // An app that does not let itself be looked at.
    return ((errno == EACCES) || (errno == EPERM)) && (cgroup.str().find("/app.slice/app-") != std::string::npos);
}

/** True when the process PID was started by FROM, or by a child of it. */
inline bool descends(pid_t pid, pid_t from, const std::string& proc = "/proc")
{
    for (int i = 0; (i < 16) && (pid > 1) && (from > 1); i++)
    {
        if (pid == from)
        {
            return true;
        }

        std::ifstream file(proc + "/" + std::to_string(pid) + "/stat");
        std::string line;
        std::getline(file, line);
        const auto end = line.rfind(')'); // the name before it may hold anything
        if (end == std::string::npos)
        {
            return false;
        }

        std::istringstream rest(line.substr(end + 1));
        std::string state;
        pid = 0;
        rest >> state >> pid;
    }

    return false;
}
}

#ifdef WAYLAND_SERVER_CORE_H
namespace kite
{
/** Keeps those protocols from the clients of DISPLAY that are in a sandbox. */
class sandbox_t
{
  public:
    explicit sandbox_t(wl_display *display) : display(display)
    {
        created.owner  = this;
        created.link.notify = [] (wl_listener *listener, void *data)
        {
            created_t *c = wl_container_of(listener, c, link);
            c->owner->look_at(static_cast<wl_client*>(data));
        };
        wl_display_add_client_created_listener(display, &created.link);
        wl_display_set_global_filter(display, [] (const wl_client *client, const wl_global *global, void *data)
        {
            return static_cast<sandbox_t*>(data)->may_see(const_cast<wl_client*>(client), global);
        }, this);
    }

    ~sandbox_t()
    {
        wl_display_set_global_filter(display, nullptr, nullptr);
        wl_list_remove(&created.link.link);
        for (auto& [_, k] : clients)
        {
            wl_list_remove(&k.gone.link);
        }
    }

    sandbox_t(const sandbox_t&) = delete;
    sandbox_t& operator =(const sandbox_t&) = delete;

    bool holds(wl_client *client)
    {
        auto it = clients.find(client);
        return (it != clients.end() ? it->second : look_at(client)).shut;
    }

    /** For the tests, which have no Flatpak: PID is as if in one. */
    void pretend(pid_t pid)
    {
        pretended.insert(pid);
    }

  private:
    struct known_t
    {
        sandbox_t *owner = nullptr;
        wl_client *client = nullptr;
        bool shut = false;
        wl_listener gone{};
    };

    struct created_t
    {
        sandbox_t *owner = nullptr;
        wl_listener link{};
    };

    wl_display *display;
    created_t created;
    std::map<wl_client*, known_t> clients; // (a map's entries stay where they are)
    std::set<pid_t> pretended;

    known_t& look_at(wl_client *client)
    {
        auto& k = clients[client];
        if (k.owner)
        {
            return k;
        }

        pid_t pid = 0;
        wl_client_get_credentials(client, &pid, nullptr, nullptr);
        k.owner  = this;
        k.client = client;
        k.shut   = pretended.count(pid) || in_a_sandbox(pid);
        k.gone.notify = [] (wl_listener *listener, void*)
        {
            known_t *known = wl_container_of(listener, known, gone);
            auto owner  = known->owner;
            auto client = known->client;
            wl_list_remove(&known->gone.link);
            owner->clients.erase(client);
        };
        wl_client_add_destroy_listener(client, &k.gone);
        return k;
    }

    bool may_see(wl_client *client, const wl_global *global)
    {
        auto interface = wl_global_get_interface(global);
        return !interface || !for_the_session(interface->name) || !holds(client);
    }
};
}
#endif
