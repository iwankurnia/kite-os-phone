//! Turns ad-blocking lists (EasyList and others) into content rules for WebKit.
//!
//!     kite-browser-filters OUT_DIR LIST...
//!
//! writes OUT_DIR/network.json (what is not loaded), OUT_DIR/hide.json (what is
//! not shown) and OUT_DIR/counts.json. Brave's adblock-rust reads the lists and
//! translates single rules; three things it leaves open are done here:
//!
//! * "||t.co^" must not match t.com: the end of a host name is made explicit;
//! * "example.com#@#.ad" (do not hide this here) takes the site out of the
//!   general rule, and $generichide / $elemhide switch hiding off for a site;
//! * selectors with the same sites become one rule: WebKit keeps far less.
//!
//! The lists are data from the internet: a line that makes no sense is left
//! out, and nothing in a list can do more than block, hide or allow.

use adblock::content_blocking::{CbRule, CbRuleEquivalent, CbType, ignore_previous_fp_documents};
use adblock::lists::{ParseOptions, ParsedLine, parse_filter};
use std::collections::{BTreeMap, BTreeSet, HashSet};
use std::process::ExitCode;

/// WebKit refuses a list with more (ContentExtensionParser.cpp, maxRuleCount).
const MOST_RULES: usize = 149_000;
/// Selectors per rule: WebKit drops the whole rule when one of them is wrong.
const SELECTORS: usize = 100;

#[derive(Default)]
struct Rules {
    block: Vec<CbRule>,
    allow: Vec<CbRule>,
    /// selector -> sites it is hidden on (empty set: everywhere), sites it is not
    hide: BTreeMap<String, Hide>,
    /// sites with nothing hidden at all, and with no general rules
    no_hiding: BTreeSet<String>,
    no_general: BTreeSet<String>,
    skipped: usize,
}

#[derive(Default)]
struct Hide {
    everywhere: bool,
    on: BTreeSet<String>,
    not_on: BTreeSet<String>,
}

/// WebKit's own small language for addresses: a mistake in one rule costs the
/// whole list, so what is not surely understood is left out.
fn understood(filter: &str) -> bool {
    let mut chars = filter.chars();
    let mut depth = 0i32;
    let mut last = ' ';
    while let Some(c) = chars.next() {
        match c {
            '\\' => match chars.next() {
                Some(n) if n.is_ascii_punctuation() => {}
                _ => return false,
            },
            '|' | '{' | '}' => return false,
            '*' | '+' | '?' if "*+?".contains(last) => return false,
            '(' => depth += 1,
            ')' => depth -= 1,
            _ if !c.is_ascii() || c.is_ascii_control() => return false,
            _ => {}
        }
        if depth < 0 {
            return false;
        }
        last = c;
    }
    depth == 0 && !filter.is_empty() && filter.len() < 2000
}

/// The host of "||host^..." when the "^" stands directly behind it.
fn host_then_separator(line: &str) -> Option<&str> {
    let rest = line.trim_start_matches("@@").strip_prefix("||")?;
    let end = rest.find(|c: char| !(c.is_ascii_alphanumeric() || c == '.' || c == '-'))?;
    rest[end..].starts_with('^').then(|| &rest[..end])
}

fn end_of_host(rule: &mut CbRule, line: &str) {
    if let Some(host) = host_then_separator(line) {
        let escaped = host.to_lowercase().replace('.', "\\.").replace('-', "\\-");
        let plain = host.to_lowercase().replace('.', "\\.");
        for form in [escaped, plain] {
            if rule.trigger.url_filter.ends_with(&form) {
                rule.trigger.url_filter.push_str("[/:]");
                return;
            }
        }
    }
}

/// "@@||site^$generichide": which site, and whether all hiding is meant.
fn hiding_exception(line: &str) -> Option<(String, bool)> {
    let (address, options) = line.strip_prefix("@@")?.rsplit_once('$')?;
    let all = options.split(',').any(|o| matches!(o, "elemhide" | "ehide" | "document" | "doc"));
    let general = options.split(',').any(|o| matches!(o, "generichide" | "ghide"));
    if !all && !general {
        return None;
    }
    let host = address.strip_prefix("||")?;
    let host = host.strip_suffix('^').unwrap_or(host);
    // A part of a site cannot be said with a domain: rather hide too much there.
    (host.contains('.') && host.chars().all(|c| c.is_ascii_alphanumeric() || c == '.' || c == '-'))
        .then(|| (format!("*{}", host.to_lowercase()), all))
}

/// "[href^=...]" is asked of every element of every page, "a[href^=...]" of links only, and only links have one that
/// matters; "[title^=...]" stands on links and pictures. ABPindo has 2,900 of these: measured in WebKit, a page of
/// 17,000 elements took 1.6 s with them as they are and 0.2 s without (tests/browser/probe/hiding.py).
fn cheap(selector: &str) -> Vec<String> {
    if selector.starts_with("[href") {
        vec![format!("a{selector}")]
    } else if selector.starts_with("[title") {
        vec![format!("a{selector}"), format!("img{selector}")]
    } else {
        vec![selector.to_owned()]
    }
}

fn read(line: &str, rules: &mut Rules) {
    if let Some((site, all)) = hiding_exception(line) {
        if all { &mut rules.no_hiding } else { &mut rules.no_general }.insert(site);
    }
    let unhide = line.contains("#@#");
    let Ok(parsed) = parse_filter(line, true, ParseOptions::default()) else {
        return;
    };
    if !matches!(parsed, ParsedLine::Network(_)) {
        let Ok(rule) = CbRuleEquivalent::try_from(parsed) else {
            rules.skipped += 1;
            return;
        };
        for rule in rule {
            let Some(selector) = rule.action.selector else { continue };
            let (on, not_on) = (rule.trigger.if_domain, rule.trigger.unless_domain);
            for selector in cheap(&selector) {
                let entry = rules.hide.entry(selector).or_default();
                let (on, not_on) = (on.clone(), not_on.clone());
                if unhide {
                    // (the translation has turned "not here" into "everywhere but here")
                    entry.not_on.extend(not_on.into_iter().flatten());
                } else if let Some(on) = on {
                    entry.on.extend(on);
                } else {
                    entry.everywhere = true;
                    entry.not_on.extend(not_on.into_iter().flatten());
                }
            }
        }
        return;
    }
    if line.contains("badfilter") {
        return;
    }
    match CbRuleEquivalent::try_from(parsed) {
        Ok(translated) => {
            for mut rule in translated {
                end_of_host(&mut rule, line);
                if !understood(&rule.trigger.url_filter) {
                    rules.skipped += 1;
                } else if rule.action.typ == CbType::IgnorePreviousRules {
                    rules.allow.push(rule);
                } else {
                    rules.block.push(rule);
                }
            }
        }
        Err(_) => rules.skipped += 1,
    }
}

fn hide_rule(selectors: &[String], on: &BTreeSet<String>, not_on: &BTreeSet<String>) -> serde_json::Value {
    let mut trigger = serde_json::json!({"url-filter": ".*"});
    // Never both: WebKit allows only one of the two.
    if !on.is_empty() {
        trigger["if-domain"] = on.iter().cloned().collect();
    } else if !not_on.is_empty() {
        trigger["unless-domain"] = not_on.iter().cloned().collect();
    }
    serde_json::json!({"trigger": trigger, "action": {"type": "css-display-none", "selector": selectors.join(",")}})
}

fn hiding(rules: &Rules) -> Vec<serde_json::Value> {
    let mut general: BTreeMap<BTreeSet<String>, Vec<String>> = BTreeMap::new();
    let mut by_site: BTreeMap<BTreeSet<String>, Vec<String>> = BTreeMap::new();
    for (selector, hide) in &rules.hide {
        if hide.everywhere {
            general.entry(hide.not_on.clone()).or_default().push(selector.clone());
        } else {
            let on: BTreeSet<_> = hide.on.difference(&hide.not_on).cloned().collect();
            if !on.is_empty() {
                by_site.entry(on).or_default().push(selector.clone());
            }
        }
    }
    let none = BTreeSet::new();
    let mut out = vec![];
    for (not_on, selectors) in &general {
        out.extend(selectors.chunks(SELECTORS).map(|s| hide_rule(s, &none, not_on)));
    }
    let nothing_here = |sites: &BTreeSet<String>| {
        serde_json::json!({"trigger": {"url-filter": ".*", "if-domain": sites}, "action": {"type": "ignore-previous-rules"}})
    };
    if !rules.no_general.is_empty() {
        out.push(nothing_here(&rules.no_general));
    }
    for (on, selectors) in &by_site {
        out.extend(selectors.chunks(SELECTORS).map(|s| hide_rule(s, on, &none)));
    }
    if !rules.no_hiding.is_empty() {
        out.push(nothing_here(&rules.no_hiding));
    }
    out
}

fn network(rules: &mut Rules) -> Vec<CbRule> {
    let mut seen = HashSet::new();
    let mut out = vec![];
    for rule in rules.block.drain(..) {
        if seen.insert(serde_json::to_string(&rule).unwrap_or_default()) {
            out.push(rule);
        }
    }
    out.append(&mut rules.allow);
    out.push(ignore_previous_fp_documents());
    out
}

fn main() -> ExitCode {
    let mut args = std::env::args().skip(1);
    let Some(folder) = args.next() else {
        eprintln!("usage: kite-browser-filters OUT_DIR LIST...");
        return ExitCode::from(2);
    };
    let lists: Vec<String> = args.collect();
    let mut rules = Rules::default();
    for path in &lists {
        let bytes = match std::fs::read(path) {
            Ok(bytes) => bytes,
            Err(why) => {
                eprintln!("{path}: {why}");
                return ExitCode::FAILURE;
            }
        };
        for line in String::from_utf8_lossy(&bytes).lines().map(str::trim) {
            if !line.is_empty() && line.len() < 20_000 {
                read(line, &mut rules);
            }
        }
    }
    let hide = hiding(&rules);
    let block = network(&mut rules);
    if block.len() > MOST_RULES || hide.len() > MOST_RULES {
        eprintln!("too many rules for WebKit: {} and {}", block.len(), hide.len());
        return ExitCode::FAILURE;
    }
    let counts = serde_json::json!({"network": block.len(), "hide": hide.len(), "selectors": rules.hide.len(), "skipped": rules.skipped});
    let write = |name: &str, text: String| std::fs::write(format!("{folder}/{name}"), text);
    let done = std::fs::create_dir_all(&folder)
        .and_then(|()| write("network.json", serde_json::to_string(&block).unwrap_or_default()))
        .and_then(|()| write("hide.json", serde_json::to_string(&hide).unwrap_or_default()))
        .and_then(|()| write("counts.json", counts.to_string()));
    if let Err(why) = done {
        eprintln!("{folder}: {why}");
        return ExitCode::FAILURE;
    }
    println!("{counts}");
    ExitCode::SUCCESS
}

#[cfg(test)]
mod tests {
    use super::*;

    fn run(lines: &[&str]) -> (Vec<CbRule>, Vec<serde_json::Value>) {
        let mut rules = Rules::default();
        lines.iter().for_each(|l| read(l, &mut rules));
        let hide = hiding(&rules);
        (network(&mut rules), hide)
    }

    #[test]
    fn a_host_ends_where_it_ends() {
        let (net, _) = run(&["||t.co^", "||ads-x.example^$third-party", "||cdn.example/ads/"]);
        assert!(net[0].trigger.url_filter.ends_with("t\\.co[/:]"), "{}", net[0].trigger.url_filter);
        assert!(net[1].trigger.url_filter.ends_with("[/:]"), "{}", net[1].trigger.url_filter);
        assert!(net[2].trigger.url_filter.ends_with("ads/"), "{}", net[2].trigger.url_filter);
    }

    #[test]
    fn exceptions_come_last() {
        let (net, _) = run(&["@@||good.example^", "||bad.example^", "||bad.example^"]);
        assert_eq!(net.len(), 3);
        assert_eq!(net[0].action.typ, CbType::Block);
        assert_eq!(net[1].action.typ, CbType::IgnorePreviousRules);
    }

    #[test]
    fn a_site_is_taken_out_of_a_general_rule() {
        let (_, hide) = run(&["##.ad", "##.banner", "shop.example#@#.ad", "news.example##.promo", "news.example##.teaser"]);
        let all = serde_json::to_string(&hide).unwrap();
        assert_eq!(hide.len(), 3, "{all}");
        assert!(all.contains(r#""unless-domain":["*shop.example"]"#), "{all}");
        assert!(all.contains(".promo,.teaser"), "{all}");
    }

    #[test]
    fn links_are_looked_for_among_links() {
        let (_, hide) = run(&[r#"##[href$="/x" i]"#, r#"shop.example#@#[href$="/x" i]"#, r#"##[data-ad]"#, r#"##[title="x"]"#]);
        let all = serde_json::to_string(&hide).unwrap();
        assert!(all.contains(r#"a[href$=\"/x\" i]"#) && all.contains("shop.example") && !all.contains(r#""[href"#), "{all}");
        assert!(all.contains(r#"img[title"#) && all.contains(r#"a[title"#), "{all}");
    }

    #[test]
    fn hiding_is_switched_off_for_a_site() {
        let (_, hide) = run(&["##.ad", "x.example##.own", "@@||x.example^$generichide", "@@||y.example^$elemhide"]);
        let kinds: Vec<_> = hide.iter().map(|r| r["action"]["type"].as_str().unwrap()).collect();
        assert_eq!(kinds, ["css-display-none", "ignore-previous-rules", "css-display-none", "ignore-previous-rules"]);
    }

    #[test]
    fn nonsense_is_left_out() {
        let (net, hide) = run(&["", "!comment", "/a{3}/", "$$$", "||", "##", "a|b|c", "\u{0}\u{1}", "example.com##+js(x)", "x##.a:style(y)"]);
        assert!(hide.is_empty());
        assert!(net.iter().all(|r| understood(&r.trigger.url_filter)));
    }

    #[test]
    fn webkit_language() {
        assert!(understood("^[^:]+:(//)?([^/]+\\.)?a\\.b[/:]"));
        for bad in ["a|b", "a{2}", "(a", "a)", "a**", "\\d", "", "é"] {
            assert!(!understood(bad), "{bad}");
        }
    }
}
