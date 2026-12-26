"""Sign-in forms as large sites build them: their structure alone, rebuilt by hand; every name and word is made up.
Each: (the page's body, what is touched, what the row is for, which fields hold what after its tap).
The row is for "login", "name", "strong" or None. After the tap: {field: "name" | "secret" | "strong"}; all others stay as they were."""

HIDE = "position:absolute;left:-9999px;opacity:0;pointer-events:none"
SMALL = "<style>label{display:block;position:relative}label span{position:absolute;left:12px;top:-4px;font-size:12px}[hidden]{display:none!important}</style>"

SHAPES = {
    # the second step's field is there from the start, out of sight; the first step is alone on the screen
    "steps-in-one": ("<form method=post action=/in><input type=email id=user name=identifier autocomplete='username webauthn' aria-label='Email or phone'>"
                     "<input type=password id=pass name=hiddenPassword tabindex=-1 aria-hidden=true style='%s'><button type=button id=go>Next</button></form>" % HIDE,
                     "user", "name", {"user": "name"}),
    "steps-off-screen": ("<form method=post action=/in><input type=email id=user name=loginfmt placeholder='Email, phone or name'>"
                         "<div style='position:absolute;left:-9999px'><input type=password id=pass name=passwd tabindex=-1 aria-hidden=true></div><button id=go>Next</button></form>",
                         "user", "name", {"user": "name"}),
    "second-step": ("<form method=post action=/in><input type=hidden name=email value='anna'><p>anna <a href=/login>Change</a></p>"
                    "<input type=password id=pass name=password autocomplete=current-password><button id=go>Sign in</button></form>", "pass", "login", {"pass": "secret"}),
    "second-step-fixed": ("<div><input id=user name=username value=anna autocomplete=username readonly><input type=password id=pass name=password autocomplete=current-password>"
                          "<div role=button id=go tabindex=0>Log in</div></div>", "pass", "login", {"pass": "secret"}),
    "labels-inside": (SMALL + "<form method=post action=/in><label><span>Mobile number or email address</span><input name=email id=user type=text></label>"
                      "<label><span>Password</span><input name=pass id=pass type=password></label><button id=go>Log in</button><a role=button href=/new>Create new account</a></form>",
                      "pass", "login", {"user": "name", "pass": "secret"}),
    "trap-for-robots": ("<form method=post action=/session><input type=hidden name=authenticity_token value=x><input name=login id=user autocomplete='username webauthn'>"
                        "<input type=text name=required_field_1 id=trap hidden><input type=password name=password id=pass autocomplete='current-password webauthn'>"
                        "<input type=hidden name=timestamp value=1><button id=go>Sign in</button></form>", "user", "login", {"user": "name", "pass": "secret"}),
    "read-only-at-first": ("<form method=post action=/in autocomplete=off><input name=userid id=user autocomplete=off readonly onfocus=\"this.removeAttribute('readonly')\">"
                           "<input type=password name=pin2 id=pass autocomplete=off readonly onfocus=\"this.removeAttribute('readonly')\"><button id=go>Continue</button></form>",
                           "user", "login", {"user": "name"}),
    "content-system": ("<form name=loginform id=loginform method=post action=/wp-login.php><p><label for=user>Username or Email Address</label><input type=text name=log id=user autocomplete=username></p>"
                       "<div><label for=pass>Password</label><input type=password name=pwd id=pass autocomplete=current-password></div><p><input type=checkbox style='width:20px;display:inline-block' name=rememberme id=keep></p>"
                       "<button id=go>Log In</button></form>", "pass", "login", {"user": "name", "pass": "secret"}),
    "keeps-its-own-state": ("<div><input id=user type=email name=email><input id=pass type=password name=password><button type=button id=go disabled>Continue</button></div><script>"
                            "const own=Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value');window.state={};"
                            "for(const e of [user,pass]){let known='';Object.defineProperty(e,'value',{configurable:true,get(){return own.get.call(this)},set(v){known=v;own.set.call(this,v)}});"
                            "e.addEventListener('input',()=>{const now=own.get.call(e);if(now!==known){known=now;state[e.id]=now;go.disabled=!(state.user&&state.pass)}})}</script>",
                            "user", "login", {"user": "name", "pass": "secret"}),
    "over-the-page": ("<input type=search name=q id=find placeholder=Search><form action=/subscribe><input type=email name=newsletter id=news placeholder='Your email'></form>"
                      "<div role=dialog style='position:fixed;inset:40px 10px auto 10px;background:#fff;z-index:9;padding:12px;border:1px solid'><input name=member id=user placeholder='Member number'>"
                      "<input type=password name=secret id=pass><button id=go type=button>Enter</button></div>", "user", "login", {"user": "name", "pass": "secret"}),
    "sign-in-beside-register": ("<form method=post action=/in class=login><input name=username id=user autocomplete=username><input type=password name=password id=pass autocomplete=current-password><button id=go>Log in</button></form>"
                                "<form method=post action=/register class=register><input type=email name=email id=email autocomplete=email><input type=password name=password id=fresh autocomplete=new-password><button>Register</button></form>",
                                "user", "login", {"user": "name", "pass": "secret"}),
    "register-beside-sign-in": ("<form method=post action=/in class=login><input name=username id=user autocomplete=username><input type=password name=password id=pass autocomplete=current-password><button id=go>Log in</button></form>"
                                "<form method=post action=/register class=register><input type=email name=email id=email autocomplete=email><input type=password name=password id=fresh autocomplete=new-password><button>Register</button></form>",
                                "fresh", "strong", {"fresh": "strong"}),
    "register-long": ("<form method=post action=/signup id=signup><input name=first_name id=first placeholder='First name'><input name=last_name id=last placeholder='Last name'><input type=email name=email id=email>"
                      "<input type=email name=email2 id=email2><input type=password name=password1 id=pass><input type=password name=password2 id=again><button id=go>Join</button></form>",
                      "pass", "strong", {"pass": "strong", "again": "strong"}),
    "register-name": ("<form method=post action=/signup id=signup><input type=email name=email id=user autocomplete=email><input type=password name=password1 id=pass><input type=password name=password2 id=again><button id=go>Join</button></form>",
                      "user", None, {}),
    "change-marked": ("<form method=post action=/in><input type=text name=username autocomplete=username value=anna style='display:none'><input type=password id=old autocomplete=current-password>"
                      "<input type=password id=pass autocomplete=new-password><input type=password id=again autocomplete=new-password><button id=go>Save</button></form>",
                      "pass", "strong", {"pass": "strong", "again": "strong"}),
    "change-old-field": ("<form method=post action=/in><input type=password id=old name=old><input type=password id=pass name=new1><input type=password id=again name=new2><button id=go>Save</button></form>",
                         "old", "login", {"old": "secret"}),
    "reset": ("<h1>Choose a new password</h1><form method=post action=/reset><input type=password id=pass name=password placeholder='New password'><input type=password id=again name=confirm placeholder='Once more'><button id=go>Save</button></form>",
              "pass", "strong", {"pass": "strong", "again": "strong"}),
    "phone-number": ("<form method=post action=/in><select name=country><option>+62</option></select><input type=tel name=phone id=user placeholder='Phone number'><input type=password name=password id=pass><button id=go>Log in</button></form>",
                     "user", "login", {"user": "name", "pass": "secret"}),
    "firm-name-word": ("<form method=post action=/in><input name=company id=firm placeholder='Company ID'><input name=username id=user placeholder='User name'><input type=password name=password id=pass><button id=go>Sign in</button></form>",
                       "pass", "login", {"user": "name", "pass": "secret"}),
    "digits": ("<form method=post action=/in><input name=nik id=user inputmode=numeric placeholder='Member ID'><input type=password name=pin id=pass inputmode=numeric maxlength=6 autocomplete=off><button id=go>Masuk</button></form>",
               "pass", "login", {"user": "name", "pass": "secret"}),
    "dots-by-style": ("<form method=post action=/in><input name=user id=user><input type=text name=j_key id=pass style='-webkit-text-security:disc' autocomplete=off><button id=go>Sign in</button></form>",
                      "user", "login", {"user": "name", "pass": "secret"}),
    "button-is-a-link": ("<div class=form><input name=email id=user placeholder=E-mail><input type=password name=pw id=pass><a class=b id=go href='#'>Sign in</a><a href=/forgot>Forgotten?</a></div>",
                         "user", "login", {"user": "name", "pass": "secret"}),
    "code-by-mail": ("<form method=post action=/in><p>We have sent you six digits</p><input name=code id=user inputmode=numeric autocomplete=one-time-code><button id=go>Go</button></form>", "user", None, {}),
    "card-payment": ("<form method=post action=/pay><input name=cardnumber id=user inputmode=numeric autocomplete=cc-number><input name=cvc id=pass type=password maxlength=4 autocomplete=cc-csc><button id=go>Pay</button></form>",
                     "pass", None, {}),
    "delivery": ("<form method=post action=/order><input name=name id=first autocomplete=name><input name=email id=user type=email autocomplete=email><input name=street id=street autocomplete=street-address><input name=city id=city><button id=go>Order</button></form>",
                 "user", None, {}),
    "comment": ("<form method=post action=/comment id=commentform><textarea name=comment></textarea><input name=author id=first><input name=email id=user type=email><button id=go>Post comment</button></form>", "user", None, {}),
    "chat": ("<div id=lines></div><form><input name=message id=user placeholder='Write a message'><button id=go>Send</button></form>", "user", None, {}),
}
