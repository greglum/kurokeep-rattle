//! What has to be true of the tables whatever happened.

use crate::base::{ask, ask_one};
use pgclient::Connection;

/// The tables without what differs from run to run: the order of the rows, who wrote them, and the times for people.
pub fn dump(session: &mut Connection) -> Result<String, String> {
    let parts = [
        "SELECT 'entry', request_id, app_id, principal_id, api_key_id, key_hash, request_hash, month, held_at, \
         expires_at, issued, held_tokens, held_cost_micros, bound_tokens, bound_cost_micros, state, \
         unresolved_reason, input_tokens, output_tokens, cost_micros, dispatched, instance_id \
         FROM ledger.entries ORDER BY request_id",
        "SELECT 'total', app_id, month, tokens, cost_micros FROM ledger.totals ORDER BY app_id, month",
        "SELECT 'instance', id, alive FROM ledger.instances ORDER BY id",
        "SELECT 'app', app_id, token_limit, cost_limit_micros, max_concurrent FROM ledger.app_limits ORDER BY app_id",
        "SELECT 'principal', app_id, principal_id, token_limit, cost_limit_micros FROM ledger.principal_limits \
         ORDER BY app_id, principal_id",
        "SELECT 'key', api_key_id, cost_limit_micros FROM ledger.api_key_limits ORDER BY api_key_id",
        "SELECT 'keep', cost_limit_micros FROM ledger.keep_limit",
        "SELECT 'retention', current_past, longest_past, announced_at, clock_high FROM ledger.retention",
    ];
    let mut out = String::new();
    for part in parts {
        for row in ask(session, part)? {
            out.push_str(&row.join(" "));
            out.push('\n');
        }
    }
    Ok(out)
}

/// The first lines in which two dumps differ.
pub fn difference(wanted: &str, got: &str) -> String {
    let missing: Vec<&str> = wanted.lines().filter(|line| !got.lines().any(|other| other == *line)).collect();
    let extra: Vec<&str> = got.lines().filter(|line| !wanted.lines().any(|other| other == *line)).collect();
    format!("missing: {}; extra: {}", missing.join(" | "), extra.join(" | "))
}

fn none(session: &mut Connection, what: &str, query: &str) -> Result<(), String> {
    let rows = ask(session, query)?;
    match rows.first() {
        Some(row) => Err(format!("{what}: {} rows, such as {}", rows.len(), row.join(" "))),
        None => Ok(()),
    }
}

/// Totals are the sums of the settled rows, and no key has two rows that are not released.
pub fn sound(session: &mut Connection) -> Result<(), String> {
    none(
        session,
        "totals that are not the sum of their rows",
        "SELECT COALESCE(t.app_id, s.app_id), COALESCE(t.month, s.month), t.tokens, s.tokens, t.cost_micros, s.cost \
         FROM ledger.totals t FULL JOIN \
             (SELECT app_id, month, SUM(input_tokens::numeric + output_tokens) AS tokens, \
                     COALESCE(SUM(cost_micros), 0) AS cost \
                FROM ledger.entries WHERE state = 'settled' GROUP BY app_id, month) s \
             ON t.app_id = s.app_id AND t.month = s.month \
         WHERE COALESCE(t.tokens, 0) <> COALESCE(s.tokens, 0) OR COALESCE(t.cost_micros, 0) <> COALESCE(s.cost, 0)",
    )?;
    none(
        session,
        "keys with two rows that are not released",
        "SELECT app_id, principal_id, key_hash, COUNT(*) FROM ledger.entries WHERE state <> 'released_no_charge' \
         GROUP BY app_id, principal_id, key_hash HAVING COUNT(*) > 1",
    )
}

/// No scope counts more than its limit, but for what single calls used more than their hold of `held` tokens and
/// microdollars. All rows of the scenario are of one month and were held with that amount.
pub fn within_limits(session: &mut Connection, held: u64) -> Result<(), String> {
    ask(
        session,
        &format!(
            "CREATE OR REPLACE TEMP VIEW counted AS SELECT app_id, principal_id, api_key_id, tokens, cost, \
             GREATEST(tokens - {held}, 0) AS over_tokens, GREATEST(cost - {held}, 0) AS over_cost FROM \
             (SELECT app_id, principal_id, api_key_id, \
                CASE WHEN state = 'settled' THEN input_tokens::numeric + output_tokens ELSE held_tokens END AS tokens, \
                COALESCE(CASE WHEN state = 'settled' THEN cost_micros ELSE held_cost_micros END, 0) AS cost \
              FROM ledger.entries WHERE state NOT IN ('released_no_charge', 'operator_released')) rows"
        ),
    )?;
    none(
        session,
        "apps over their limit",
        "SELECT l.app_id, SUM(c.tokens), SUM(c.cost) FROM ledger.app_limits l JOIN counted c USING (app_id) \
         GROUP BY l.app_id, l.token_limit, l.cost_limit_micros \
         HAVING SUM(c.tokens - c.over_tokens) > l.token_limit OR SUM(c.cost - c.over_cost) > l.cost_limit_micros",
    )?;
    none(
        session,
        "principals over their limit",
        "SELECT l.app_id, l.principal_id, SUM(c.tokens), SUM(c.cost) FROM ledger.principal_limits l \
         JOIN counted c USING (app_id, principal_id) \
         GROUP BY l.app_id, l.principal_id, l.token_limit, l.cost_limit_micros \
         HAVING SUM(c.tokens - c.over_tokens) > l.token_limit OR SUM(c.cost - c.over_cost) > l.cost_limit_micros",
    )?;
    none(
        session,
        "API keys over their limit",
        "SELECT l.api_key_id, SUM(c.cost) FROM ledger.api_key_limits l JOIN counted c USING (api_key_id) \
         GROUP BY l.api_key_id, l.cost_limit_micros HAVING SUM(c.cost - c.over_cost) > l.cost_limit_micros",
    )?;
    none(
        session,
        "the keep is over its limit",
        "SELECT SUM(c.cost) FROM ledger.keep_limit l CROSS JOIN counted c GROUP BY l.cost_limit_micros \
         HAVING SUM(c.cost - c.over_cost) > l.cost_limit_micros",
    )
}

/// How many rows a query counts.
pub fn number(session: &mut Connection, query: &str) -> Result<u64, String> {
    let text = ask_one(session, query)?;
    text.parse::<u64>().map_err(|_| format!("{query}: {text} is no number"))
}

/// After a start: only this instance is alive, and no hold is open.
pub fn only_alive(session: &mut Connection, instance: u128) -> Result<(), String> {
    none(session, "holds that are still open", "SELECT request_id, state FROM ledger.entries WHERE state IN ('reserved', 'dispatched')")?;
    let alive = ask(session, "SELECT encode(uuid_send(id), 'hex') FROM ledger.instances WHERE alive ORDER BY id")?;
    let wanted = format!("{instance:032x}");
    if alive.len() == 1 && alive[0][0] == wanted {
        return Ok(());
    }
    Err(format!("alive are {alive:?}, and it should be only {wanted}"))
}
