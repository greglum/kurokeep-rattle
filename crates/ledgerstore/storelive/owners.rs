//! `Calls`, which gives the right to a row only to whoever made the hold.

use crate::base::{Place, Verdict, expect, show_answer, show_applied};
use crate::relay::{Harm, Relay};
use crate::room::{Room, WINDOW};
use ledger::{Event, HoldError, MAX_AMOUNT, Reason, Request, Spent, StepError};
use ledgerstore::{Calls, DispatchSaid, HoldSaid, Job, Owned, Permit, ReleaseSaid, SettleSaid, TakeBackSaid};

const SPENT: Spent = Spent { input: 1, output: 1, cost: Some(1) };

fn mine(calls: &mut Calls, request: Request) -> Result<Owned, String> {
    match calls.hold(request, WINDOW) {
        HoldSaid::Mine(call) => Ok(call),
        HoldSaid::Earlier(first, _) => Err(format!("an earlier call {first}")),
        HoldSaid::NoHold(_) => Err("the hold was refused".to_string()),
        HoldSaid::NotHeld(_) => Err("the hold was not made".to_string()),
        HoldSaid::MaybeHeld(_) => Err("the hold is in doubt".to_string()),
    }
}

fn may_send(calls: &mut Calls, call: Owned) -> Result<Permit, String> {
    match calls.dispatch(call) {
        DispatchSaid::Go(permit) => Ok(permit),
        DispatchSaid::Stop(error) => Err(format!("stop: {}", show_applied(&Err(error)))),
        DispatchSaid::TakenBack(_) => Err("taken back".to_string()),
        DispatchSaid::StillMine(_, _) => Err("nothing was done".to_string()),
        DispatchSaid::MaybeDispatched(_) => Err("in doubt".to_string()),
    }
}

/// The ways of a call that `Calls` allows, and what it does not do for somebody who only knows the id of a row.
pub fn owner_of_a_row(place: &Place) -> Verdict {
    let mut room = Room::make(place, "owner")?;
    let (app, instance) = (room.app()?, room.gateway()?);
    let mut calls = Calls::new(place.settings(&place.address, "owner"));

    // Held, dispatched, sent and settled. The same request once more owns nothing.
    let request = room.request(app, instance);
    let call = mine(&mut calls, request)?;
    if !matches!(calls.hold(request, WINDOW), HoldSaid::Earlier(first, _) if first == request.request) {
        return Err("the same request got something else than the earlier call".to_string());
    }
    for job in [
        Job::Apply(request.request, Event::Dispatch),
        Job::Apply(request.request, Event::Release),
        Job::Undo(None, request.request, 1),
        Job::Hold(request, WINDOW),
    ] {
        expect("a job without the right to it", &calls.run(job), "NotDone(NeedsOwner)")?;
    }
    room.expect_row(request.request, "reserved 10 f")?;
    let id = may_send(&mut calls, call)?.send();
    if !matches!(calls.settle(id, SPENT), SettleSaid::Charged(_)) {
        return Err("the settlement was refused".to_string());
    }
    if !matches!(calls.settle(id, SPENT), SettleSaid::NotCharged(StepError::IsSettled)) {
        return Err("the second settlement was not refused".to_string());
    }

    // Given up before the `Dispatch`, and after one whose request was not sent.
    for is_dispatched in [false, true] {
        let request = room.request(app, instance);
        let call = mine(&mut calls, request)?;
        let unsent = if is_dispatched { may_send(&mut calls, call)?.was_not_sent() } else { call.give_up() };
        if !matches!(calls.release(unsent), ReleaseSaid::LetGo(_)) {
            return Err("the hold was not released".to_string());
        }
    }

    // A usage that doesn't fit marks the row by itself.
    let request = room.request(app, instance);
    let call = mine(&mut calls, request)?;
    let id = may_send(&mut calls, call)?.send();
    let SettleSaid::TooLarge(marked) = calls.settle(id, Spent { input: MAX_AMOUNT + 1, output: 0, cost: None }) else {
        return Err("a usage over the greatest amount was taken".to_string());
    };
    expect("the mark", &marked, "Now")?;
    room.expect_row(id, "unresolved 20 t")?;

    // The instance is retired. A refused `Dispatch` leaves nothing to release, and `AskAlive` tells the two cases apart.
    let request = room.request(app, instance);
    let call = mine(&mut calls, request)?;
    expect("alive", &calls.run(Job::AskAlive(instance)), "Alive(Some(true))")?;
    room.run(Job::Reconcile(instance, Reason::Shutdown), "Reconciled")?;
    if !matches!(calls.dispatch(call), DispatchSaid::Stop(StepError::InstanceRetired)) {
        return Err("a retired instance dispatched a call".to_string());
    }
    room.expect_row(request.request, "unresolved 20 f")?;
    for (id, wanted) in [(instance, "Alive(Some(false))"), (1, "Alive(None)")] {
        let request = room.request(app, id);
        if !matches!(calls.hold(request, WINDOW), HoldSaid::NoHold(HoldError::InstanceRetired)) {
            return Err(format!("instance {id} got a hold"));
        }
        expect("not alive", &calls.run(Job::AskAlive(id)), wanted)?;
    }
    Ok("only the owner of a row dispatches it or lets it go".to_string())
}

/// The connection is cut at the commit of a hold and of a `Dispatch`, and there is no second attempt. What is in doubt can
/// only be taken back.
pub fn owner_in_doubt(place: &Place) -> Verdict {
    let mut room = Room::make(place, "doubted")?;
    let (app, instance) = (room.app()?, room.gateway()?);
    let mut whole = Calls::new(place.settings(&place.address, "doubted"));
    let mut said = Vec::new();
    for harm in [Harm::Cut, Harm::Unheard] {
        for is_dispatch in [false, true] {
            let request = room.request(app, instance);
            let relay = Relay::start(place, harm, 3)?;
            let mut settings = place.settings(&relay.address, "doubted");
            settings.attempts = 1;
            let mut harmed = Calls::new(settings);
            let doubted = if is_dispatch {
                let call = mine(&mut whole, request)?;
                match harmed.dispatch(call) {
                    DispatchSaid::MaybeDispatched(doubted) => doubted,
                    _ => return Err("a lost dispatch is not in doubt".to_string()),
                }
            } else {
                match harmed.hold(request, WINDOW) {
                    HoldSaid::MaybeHeld(doubted) => doubted,
                    _ => return Err("a lost hold is not in doubt".to_string()),
                }
            };
            relay.await_over()?;
            let TakeBackSaid::BackNow(row) = whole.take_back(doubted) else {
                return Err("it could not be taken back".to_string());
            };
            let shown = show_applied(&row);
            said.push(shown.split('[').next().unwrap_or("").to_string());
            // Whatever arrived, no hold is left.
            let left = show_answer(&room.store.run(Job::Find(request.request)));
            if left != "FoundNothing" && !left.contains(" Released ") {
                return Err(format!("a row is left: {left}"));
            }
        }
    }
    let wanted = ["UnknownRequest", "Now", "Now", "Now"];
    if said != wanted {
        return Err(format!("taking them back said {said:?}, and not {wanted:?}"));
    }
    Ok("a hold and a dispatch in doubt are taken back, and leave no hold".to_string())
}
