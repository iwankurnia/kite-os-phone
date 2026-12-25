// The compositor's side of kite_motion_v1 (compositor/protocols/
// kite-motion-v1.xml, docs/MOTION-CONTRACT.md): what an app or the shell says
// about a surface, kept beside that surface, and the answers to it. What it
// means is kite-mobile-motion.cpp's business (motion_listener_t).
//
// Lifetimes: a motion object belongs to its wl_resource. Its surface may go
// first (it is then inert) and so may the plug-in (every object is then made
// inert, and the client's later requests do nothing).
#pragma once

#include "kite-motion-tuning.hpp"
#include "kite-motion-v1-protocol.h"

#include <wayfire/core.hpp>
#include <wayfire/nonstd/wlroots-full.hpp>
#include <wayfire/util.hpp>

#include <algorithm>
#include <memory>
#include <set>
#include <vector>

namespace kite
{
namespace motion
{
class motion_surface_t;

class motion_listener_t
{
  public:
    virtual ~motion_listener_t() = default;
    virtual void on_role(motion_surface_t *s) = 0;
    /** Announced: what is on the screen now is the page to move away from. */
    virtual void on_page(motion_surface_t *s) = 0;
    /** A commit with a picture, after page() or ack_back(). */
    virtual void on_new_frame(motion_surface_t *s) = 0;
    virtual void on_back_kind(motion_surface_t *s) = 0;
    virtual void on_forget_pages(motion_surface_t *s) = 0;
    virtual void on_follow_finger(motion_surface_t *s) = 0;
    virtual void on_show(motion_surface_t *s, bool in) = 0;
    /** The object or its surface goes; S must not be kept. */
    virtual void on_gone(motion_surface_t *s) = 0;
    virtual void first_insets(motion_surface_t *s) = 0;
};

struct insets_t
{
    int top = 0, right = 0, bottom = 0, left = 0;

    bool operator ==(const insets_t& o) const
    {
        return (top == o.top) && (right == o.right) && (bottom == o.bottom) && (left == o.left);
    }
};

class motion_surface_t
{
  public:
    wl_resource *resource  = nullptr;
    wlr_surface *surface   = nullptr; // null: inert
    motion_listener_t *who = nullptr;

    int role = -1; // not said
    int back = KITE_MOTION_SURFACE_V1_BACK_LEAVE;
    uint32_t dismiss = KITE_MOTION_SURFACE_V1_DISMISS_DRAG | KITE_MOTION_SURFACE_V1_DISMISS_OUTSIDE |
        KITE_MOTION_SURFACE_V1_DISMISS_BACK;
    uint32_t colour = 0xf3f3f3;
    bool colour_said = false;
    double head = 0;          // the title row, which stays when the page moves
    int field[4]{0, 0, 0, 0}; // the cursor's line: x, y, width, height (0: not said)

    // page(), until the commit it belongs to.
    bool page_waits = false;
    uint32_t page_serial = 0;
    int page_kind = 0, page_levels = 0;
    // back(): sent, and answered with the next commit.
    uint32_t back_serial = 0;
    bool answer_waits = false;

    void send_page_done(uint32_t serial)
    {
        if (resource)
        {
            kite_motion_surface_v1_send_page_done(resource, serial);
        }
    }

    uint32_t send_back()
    {
        if (resource)
        {
            kite_motion_surface_v1_send_back(resource, ++back_serial);
        }

        return back_serial;
    }

    void send_dismissed(uint32_t reason)
    {
        if (resource)
        {
            kite_motion_surface_v1_send_dismissed(resource, reason);
        }
    }

    void send_visibility(uint32_t state)
    {
        if (resource && (state != told_visibility))
        {
            told_visibility = state;
            kite_motion_surface_v1_send_visibility(resource, state);
        }
    }

    void send_insets(const insets_t& i)
    {
        if (resource && (!told_insets || !(i == insets)))
        {
            told_insets = true;
            insets = i;
            kite_motion_surface_v1_send_insets(resource, i.top, i.right, i.bottom, i.left);
        }
    }

    motion_surface_t(wl_resource *resource, wlr_surface *surface, motion_listener_t *who) :
        resource(resource), surface(surface), who(who)
    {
        on_commit.set_callback([this] (void*)
        {
            // After Wayfire's own listener: the surface's node has the new
            // picture already, and no frame has been painted since.
            if ((page_waits || answer_waits) && this->surface && this->who &&
                (this->surface->current.committed & WLR_SURFACE_STATE_BUFFER))
            {
                this->who->on_new_frame(this);
            }
        });
        on_destroy.set_callback([this] (void*) { forget(); });
        on_commit.connect(&surface->events.commit);
        on_destroy.connect(&surface->events.destroy);
    }

    /** From here on it says nothing and nothing is asked of it. */
    void forget()
    {
        if (!surface)
        {
            return;
        }

        on_commit.disconnect();
        on_destroy.disconnect();
        if (who)
        {
            who->on_gone(this);
        }

        surface = nullptr;
        who     = nullptr;
    }

  private:
    wf::wl_listener_wrapper on_commit, on_destroy;
    uint32_t told_visibility = 0xffffffff;
    insets_t insets;
    bool told_insets = false;
};

class motion_protocol_t
{
  public:
    motion_protocol_t(wl_display *display, motion_listener_t *who) : who(who)
    {
        instance() = this;
        global = wl_global_create(display, &kite_motion_manager_v1_interface, 2, this, bind);
    }

    ~motion_protocol_t()
    {
        instance() = nullptr;
        if (global)
        {
            wl_global_destroy(global);
        }

        // The clients' objects outlive the plug-in: inert, and without a
        // way back into its code but the request table below. (The plug-in
        // is therefore not unloadable.)
        for (auto s : std::set<motion_surface_t*>(all))
        {
            s->who = nullptr;
            s->forget();
        }
    }

    motion_protocol_t(const motion_protocol_t&) = delete;
    motion_protocol_t& operator =(const motion_protocol_t&) = delete;

    motion_surface_t *find(wlr_surface *surface) const
    {
        for (auto s : all)
        {
            if (surface && (s->surface == surface))
            {
                return s;
            }
        }

        return nullptr;
    }

    const std::set<motion_surface_t*>& surfaces() const
    {
        return all;
    }

  private:
    motion_listener_t *who;
    wl_global *global = nullptr;
    std::set<motion_surface_t*> all;

    static motion_protocol_t*& instance()
    {
        static motion_protocol_t *one = nullptr;
        return one;
    }

    static void bind(wl_client *client, void*, uint32_t version, uint32_t id)
    {
        auto r = wl_resource_create(client, &kite_motion_manager_v1_interface, version, id);
        if (!r)
        {
            wl_client_post_no_memory(client);
            return;
        }

        wl_resource_set_implementation(r, &manager_requests(), nullptr, nullptr);
    }

    static void destroy(wl_client*, wl_resource *r)
    {
        wl_resource_destroy(r);
    }

    static const struct kite_motion_manager_v1_interface& manager_requests()
    {
        static const struct kite_motion_manager_v1_interface table = [] ()
        {
            struct kite_motion_manager_v1_interface t{};
            t.destroy     = destroy;
            t.get_surface = get_surface;
            return t;
        } ();
        return table;
    }

    static void get_surface(wl_client *client, wl_resource *manager, uint32_t id, wl_resource *surface)
    {
        auto self = instance();
        auto ws   = wlr_surface_from_resource(surface);
        if (self && self->find(ws))
        {
            wl_resource_post_error(manager, KITE_MOTION_MANAGER_V1_ERROR_ALREADY_EXISTS,
                "this surface has a motion object already");
            return;
        }

        auto r = wl_resource_create(client, &kite_motion_surface_v1_interface, wl_resource_get_version(manager), id);
        if (!r)
        {
            wl_client_post_no_memory(client);
            return;
        }

        auto s = self ? new motion_surface_t(r, ws, self->who) : nullptr;
        wl_resource_set_implementation(r, &surface_requests(), s, gone);
        if (s)
        {
            self->all.insert(s);
            self->who->first_insets(s);
        }
    }

    static void gone(wl_resource *r)
    {
        auto s = static_cast<motion_surface_t*>(wl_resource_get_user_data(r));
        if (!s)
        {
            return;
        }

        s->resource = nullptr;
        s->forget();
        if (auto self = instance())
        {
            self->all.erase(s);
        }

        delete s;
    }

    /** The object, when there is still something behind it. */
    static motion_surface_t *of(wl_resource *r)
    {
        auto s = static_cast<motion_surface_t*>(wl_resource_get_user_data(r));
        return s && s->surface && s->who ? s : nullptr;
    }

    static bool valid(wl_resource *r, bool ok)
    {
        if (!ok)
        {
            wl_resource_post_error(r, KITE_MOTION_SURFACE_V1_ERROR_INVALID_ARGUMENT, "no such value");
        }

        return ok;
    }

    static const struct kite_motion_surface_v1_interface& surface_requests()
    {
        static const struct kite_motion_surface_v1_interface table = [] ()
        {
            struct kite_motion_surface_v1_interface t{};
            t.destroy  = destroy;
            t.set_role = [] (wl_client*, wl_resource *r, uint32_t role)
            {
                auto s = of(r);
                if (valid(r, role <= KITE_MOTION_SURFACE_V1_ROLE_TASK_VIEW) && s && (s->role < 0) &&
                    !s->surface->mapped)
                {
                    s->role = role;
                    s->who->on_role(s);
                }
            };
            t.page = [] (wl_client*, wl_resource *r, uint32_t serial, uint32_t kind)
            {
                auto s = of(r);
                if (!valid(r, kind <= KITE_MOTION_SURFACE_V1_PAGE_RESET) || !s)
                {
                    return;
                }

                const bool again = s->page_waits;
                if (again)
                {
                    s->send_page_done(s->page_serial); // the one before is part of this one
                }

                const bool push = kind == KITE_MOTION_SURFACE_V1_PAGE_PUSH;
                s->page_levels = push ? ((again && (s->page_kind == (int)kind)) ?
                    std::min(s->page_levels + 1, tuning::MOST_PAGES) : 1) : 0;
                s->page_kind   = kind;
                s->page_serial = serial;
                s->page_waits  = true;
                if (!again)
                {
                    s->who->on_page(s);
                }
            };
            t.set_back = [] (wl_client*, wl_resource *r, uint32_t kind)
            {
                auto s = of(r);
                if (valid(r, kind <= KITE_MOTION_SURFACE_V1_BACK_QUIET) && s)
                {
                    s->back = kind;
                    s->who->on_back_kind(s);
                }
            };
            t.ack_back = [] (wl_client*, wl_resource *r, uint32_t serial)
            {
                auto s = of(r);
                if (s && (serial == s->back_serial))
                {
                    s->answer_waits = true;
                }
            };
            t.forget_pages = [] (wl_client*, wl_resource *r)
            {
                if (auto s = of(r))
                {
                    s->who->on_forget_pages(s);
                }
            };
            t.set_page_colour = [] (wl_client*, wl_resource *r, uint32_t rgb)
            {
                if (auto s = of(r))
                {
                    s->colour = rgb & 0xffffff;
                    s->colour_said = true;
                }
            };
            t.set_dismiss = [] (wl_client*, wl_resource *r, uint32_t ways)
            {
                auto s = of(r);
                if (valid(r, ways <= 7) && s)
                {
                    s->dismiss = ways;
                }
            };
            t.follow_finger = [] (wl_client*, wl_resource *r)
            {
                if (auto s = of(r))
                {
                    s->who->on_follow_finger(s);
                }
            };
            t.show = [] (wl_client*, wl_resource *r)
            {
                if (auto s = of(r))
                {
                    s->who->on_show(s, true);
                }
            };
            t.hide = [] (wl_client*, wl_resource *r)
            {
                if (auto s = of(r))
                {
                    s->who->on_show(s, false);
                }
            };
            t.set_field = [] (wl_client*, wl_resource *r, int32_t x, int32_t y, int32_t width, int32_t height)
            {
                if (auto s = of(r))
                {
                    s->field[0] = x;
                    s->field[1] = y;
                    s->field[2] = width;
                    s->field[3] = std::max(0, height);
                }
            };
            t.set_head = [] (wl_client*, wl_resource *r, uint32_t height)
            {
                if (auto s = of(r))
                {
                    s->head = std::min(height, 4096u);
                }
            };
            return t;
        } ();
        return table;
    }
};
}
}
