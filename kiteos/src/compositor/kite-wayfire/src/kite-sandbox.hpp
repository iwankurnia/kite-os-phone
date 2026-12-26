// Who is in a sandbox (a Flatpak), and who was started by whom.
//
// What such a program is not shown of the compositor (layer shell, copies of the
// screen, the clipboard's back door, a keyboard of its own, the lock screen) is
// said in KiteOS's Wayfire itself: patches/wayfire/22. A display has room for one
// filter, X11 programs' scaling needs it too, and a plug-in that set its own took
// that away. The rule for who is in a sandbox is the same there: change both.
#pragma once

#include <cerrno>
#include <fstream>
#include <sstream>
#include <string>
#include <sys/types.h>
#include <unistd.h>

namespace kite
{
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
