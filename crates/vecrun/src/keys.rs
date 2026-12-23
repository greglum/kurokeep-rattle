//! Requests for HMAC, HKDF and PBKDF2 (crate `kdf`) and for the comparisons of crate `ct`.

use crate::guard;
use crate::requests::{ARITY, Answer, Stop, accept_if, bytes, hexed, hexed_or, number};

const MISMATCH: &str = "tag-mismatch";
const SIZE: &str = "size";
const LABEL: &str = "label-context-or-size";

pub fn hmac_sha256(args: &[&[u8]]) -> Answer {
    let [key, message] = args else { return Err(ARITY) };
    Ok(hexed(&kdf::hmac(&bytes(key)?, &bytes(message)?)))
}

pub fn hmac_sha384(args: &[&[u8]]) -> Answer {
    let [key, message] = args else { return Err(ARITY) };
    Ok(hexed(&kdf::hmac384(&bytes(key)?, &bytes(message)?)))
}

pub fn hmac_sha512(args: &[&[u8]]) -> Answer {
    let [key, message] = args else { return Err(ARITY) };
    Ok(hexed(&kdf::hmac512(&bytes(key)?, &bytes(message)?)))
}

pub fn hmac_verify(args: &[&[u8]]) -> Answer {
    let [key, message, tag] = args else { return Err(ARITY) };
    let good = kdf::verify(&bytes(key)?, &bytes(message)?, &bytes(tag)?);
    accept_if(good, b"ok", MISMATCH)
}

pub fn hmac_sha384_verify(args: &[&[u8]]) -> Answer {
    let [key, message, tag] = args else { return Err(ARITY) };
    let good = kdf::verify384(&bytes(key)?, &bytes(message)?, &bytes(tag)?);
    accept_if(good, b"ok", MISMATCH)
}

pub fn hmac_sha512_verify(args: &[&[u8]]) -> Answer {
    let [key, message, tag] = args else { return Err(ARITY) };
    let good = kdf::verify512(&bytes(key)?, &bytes(message)?, &bytes(tag)?);
    accept_if(good, b"ok", MISMATCH)
}

pub fn hkdf_extract(args: &[&[u8]]) -> Answer {
    let [salt, ikm] = args else { return Err(ARITY) };
    Ok(hexed(&kdf::hkdf_extract(&bytes(salt)?, &bytes(ikm)?)))
}

pub fn hkdf_extract384(args: &[&[u8]]) -> Answer {
    let [salt, ikm] = args else { return Err(ARITY) };
    Ok(hexed(&kdf::hkdf_extract384(&bytes(salt)?, &bytes(ikm)?)))
}

pub fn hkdf_expand(args: &[&[u8]]) -> Answer {
    let [prk, info, size] = args else { return Err(ARITY) };
    let size = number(size)? as usize;
    hexed_or(guard::hkdf_expand(&bytes(prk)?, &bytes(info)?, size), SIZE)
}

pub fn hkdf_expand384(args: &[&[u8]]) -> Answer {
    let [prk, info, size] = args else { return Err(ARITY) };
    let size = number(size)? as usize;
    hexed_or(guard::hkdf_expand384(&bytes(prk)?, &bytes(info)?, size), SIZE)
}

/// The size of HKDF-Expand-Label is 16 bits in the functions of `kdf`, so a larger one cannot be
/// passed to them. It is refused here, under its own reason.
fn label_size(field: &[u8]) -> Result<u16, Stop> {
    let size = number(field)?;
    if size > 0xffff {
        return Err(Stop::Refused("size-over-16-bits"));
    }
    Ok(size as u16)
}

pub fn hkdf_expand_label(args: &[&[u8]]) -> Answer {
    let [secret, label, context, size] = args else { return Err(ARITY) };
    let size = label_size(size)?;
    let (secret, label, context) = (bytes(secret)?, bytes(label)?, bytes(context)?);
    hexed_or(guard::hkdf_expand_label(&secret, &label, &context, size), LABEL)
}

pub fn hkdf_expand_label384(args: &[&[u8]]) -> Answer {
    let [secret, label, context, size] = args else { return Err(ARITY) };
    let size = label_size(size)?;
    let (secret, label, context) = (bytes(secret)?, bytes(label)?, bytes(context)?);
    hexed_or(guard::hkdf_expand_label384(&secret, &label, &context, size), LABEL)
}

pub fn pbkdf2(args: &[&[u8]]) -> Answer {
    let [password, salt, iterations, size] = args else { return Err(ARITY) };
    let iterations = number(iterations)?;
    let size = number(size)? as usize;
    let key = guard::pbkdf2(&bytes(password)?, &bytes(salt)?, iterations, size);
    hexed_or(key, "iterations-or-size")
}

pub fn ct_equal(args: &[&[u8]]) -> Answer {
    let [left, right] = args else { return Err(ARITY) };
    accept_if(ct::equal(&bytes(left)?, &bytes(right)?), b"true", "unequal")
}

pub fn ct_is_zero(args: &[&[u8]]) -> Answer {
    let [data] = args else { return Err(ARITY) };
    accept_if(ct::is_zero(&bytes(data)?), b"true", "nonzero")
}
