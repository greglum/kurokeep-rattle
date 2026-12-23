//! Requests for AES and AES-GCM (crate `aes_gcm`). The key's length picks AES-128 or AES-256.

use crate::guard;
use crate::requests::{ARITY, Answer, Stop, block, bytes, hexed, hexed_or};

const KEY_LENGTH: &str = "key-length";

pub fn block128(args: &[&[u8]]) -> Answer {
    let [key, plaintext] = args else { return Err(ARITY) };
    let key = block::<16>(key, KEY_LENGTH)?;
    let plaintext = block::<16>(plaintext, "block-length")?;
    Ok(hexed(&aes_gcm::aes128_encrypt_block(&key, &plaintext)))
}

pub fn block256(args: &[&[u8]]) -> Answer {
    let [key, plaintext] = args else { return Err(ARITY) };
    let key = block::<32>(key, KEY_LENGTH)?;
    let plaintext = block::<16>(plaintext, "block-length")?;
    Ok(hexed(&aes_gcm::aes256_encrypt_block(&key, &plaintext)))
}

pub fn gcm_seal(args: &[&[u8]]) -> Answer {
    let [key, nonce, aad, plaintext] = args else { return Err(ARITY) };
    let nonce = block::<12>(nonce, "nonce-length")?;
    let (aad, plaintext) = (bytes(aad)?, bytes(plaintext)?);
    let sealed = if bytes(key)?.len() == 16 {
        guard::gcm_seal128(&block::<16>(key, KEY_LENGTH)?, &nonce, &aad, &plaintext)
    } else {
        guard::gcm_seal256(&block::<32>(key, KEY_LENGTH)?, &nonce, &aad, &plaintext)
    };
    hexed_or(sealed, "input-too-long")
}

pub fn gcm_open(args: &[&[u8]]) -> Answer {
    let [key, nonce, aad, sealed] = args else { return Err(ARITY) };
    let nonce = block::<12>(nonce, "nonce-length")?;
    let (aad, sealed) = (bytes(aad)?, bytes(sealed)?);
    let opened = match bytes(key)?.len() {
        16 => guard::gcm_open128(&block::<16>(key, KEY_LENGTH)?, &nonce, &aad, &sealed),
        32 => guard::gcm_open256(&block::<32>(key, KEY_LENGTH)?, &nonce, &aad, &sealed),
        _ => return Err(Stop::Refused(KEY_LENGTH)),
    };
    hexed_or(opened, "not-authentic")
}
