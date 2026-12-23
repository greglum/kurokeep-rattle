//! Requests for the digests, ChaCha20-Poly1305 and X25519.

use crate::guard;
use crate::requests::{ARITY, Answer, block, bytes, hexed, hexed_or_none, number};

pub fn sha256_digest(args: &[&[u8]]) -> Answer {
    let [message] = args else { return Err(ARITY) };
    Ok(hexed(&sha256::digest(&bytes(message)?)))
}

pub fn sha384_digest(args: &[&[u8]]) -> Answer {
    let [message] = args else { return Err(ARITY) };
    Ok(hexed(&sha512::digest384(&bytes(message)?)))
}

pub fn sha512_digest(args: &[&[u8]]) -> Answer {
    let [message] = args else { return Err(ARITY) };
    Ok(hexed(&sha512::digest512(&bytes(message)?)))
}

pub fn chacha20(args: &[&[u8]]) -> Answer {
    let [key, counter, nonce, data] = args else { return Err(ARITY) };
    let key = block::<32>(key)?;
    let nonce = block::<12>(nonce)?;
    let counter = number(counter)?;
    let mut data = bytes(data)?;
    if !guard::chacha20(&key, counter, &nonce, &mut data) {
        return Err("data too long");
    }
    Ok(hexed(&data))
}

pub fn poly1305(args: &[&[u8]]) -> Answer {
    let [key, message] = args else { return Err(ARITY) };
    let key = block::<32>(key)?;
    Ok(hexed(&chacha20poly1305::poly1305(&key, &bytes(message)?)))
}

pub fn aead_seal(args: &[&[u8]]) -> Answer {
    let [key, nonce, aad, plaintext] = args else { return Err(ARITY) };
    let key = block::<32>(key)?;
    let nonce = block::<12>(nonce)?;
    match guard::seal(&key, &nonce, &bytes(aad)?, &bytes(plaintext)?) {
        Some(sealed) => Ok(hexed(&sealed)),
        None => Err("plaintext too long"),
    }
}

pub fn aead_open(args: &[&[u8]]) -> Answer {
    let [key, nonce, aad, sealed] = args else { return Err(ARITY) };
    let key = block::<32>(key)?;
    let nonce = block::<12>(nonce)?;
    Ok(hexed_or_none(guard::open(&key, &nonce, &bytes(aad)?, &bytes(sealed)?)))
}

pub fn x25519_shared(args: &[&[u8]]) -> Answer {
    let [scalar, u] = args else { return Err(ARITY) };
    let scalar = block::<32>(scalar)?;
    let u = block::<32>(u)?;
    Ok(hexed(&x25519::x25519(&scalar, &u)))
}
