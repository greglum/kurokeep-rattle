//! Requests for HMAC, HKDF and PBKDF2 (crate `kdf`) and for the comparisons of crate `ct`.

use crate::guard;
use crate::requests::{ARITY, Answer, bytes, hexed, number};

const TOO_LONG: &str = "length too large";

fn verdict(yes: bool, when_true: &[u8], when_false: &[u8]) -> Vec<u8> {
    if yes { when_true.to_vec() } else { when_false.to_vec() }
}

pub fn hmac_sha256(args: &[&[u8]]) -> Answer {
    let [key, message] = args else { return Err(ARITY) };
    Ok(hexed(&kdf::hmac(&bytes(key)?, &bytes(message)?)))
}

pub fn hmac_verify(args: &[&[u8]]) -> Answer {
    let [key, message, tag] = args else { return Err(ARITY) };
    let good = kdf::verify(&bytes(key)?, &bytes(message)?, &bytes(tag)?);
    Ok(verdict(good, b"ok", b"bad"))
}

pub fn hkdf_extract(args: &[&[u8]]) -> Answer {
    let [salt, ikm] = args else { return Err(ARITY) };
    Ok(hexed(&kdf::hkdf_extract(&bytes(salt)?, &bytes(ikm)?)))
}

pub fn hkdf_expand(args: &[&[u8]]) -> Answer {
    let [prk, info, size] = args else { return Err(ARITY) };
    let size = number(size)? as usize;
    match guard::hkdf_expand(&bytes(prk)?, &bytes(info)?, size) {
        Some(okm) => Ok(hexed(&okm)),
        None => Err(TOO_LONG),
    }
}

pub fn hkdf_expand_label(args: &[&[u8]]) -> Answer {
    let [secret, label, context, size] = args else { return Err(ARITY) };
    let size = number(size)?;
    if size > 0xffff {
        return Err(TOO_LONG);
    }
    let (secret, label, context) = (bytes(secret)?, bytes(label)?, bytes(context)?);
    match guard::hkdf_expand_label(&secret, &label, &context, size as u16) {
        Some(okm) => Ok(hexed(&okm)),
        None => Err("label, context or length out of range"),
    }
}

pub fn pbkdf2(args: &[&[u8]]) -> Answer {
    let [password, salt, iterations, size] = args else { return Err(ARITY) };
    let iterations = number(iterations)?;
    let size = number(size)? as usize;
    match guard::pbkdf2(&bytes(password)?, &bytes(salt)?, iterations, size) {
        Some(key) => Ok(hexed(&key)),
        None => Err("iterations or length out of range"),
    }
}

pub fn ct_equal(args: &[&[u8]]) -> Answer {
    let [left, right] = args else { return Err(ARITY) };
    Ok(verdict(ct::equal(&bytes(left)?, &bytes(right)?), b"true", b"false"))
}

pub fn ct_is_zero(args: &[&[u8]]) -> Answer {
    let [data] = args else { return Err(ARITY) };
    Ok(verdict(ct::is_zero(&bytes(data)?), b"true", b"false"))
}
