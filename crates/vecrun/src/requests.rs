//! The line protocol: parsing of fields, and one dispatch line per request. The handlers are in
//! `ciphers`, `keys` and `text`. The crate's README describes the protocol.

use crate::{ciphers, keys, text};

const MAX_LINE: usize = 4 * 1024 * 1024;

pub type Answer = Result<Vec<u8>, &'static str>;

pub const ARITY: &str = "wrong number of fields";

pub fn answer(line: &[u8]) -> Vec<u8> {
    match dispatch(line) {
        Ok(answer) => answer,
        Err(reason) => {
            let mut answer = b"error ".to_vec();
            answer.extend_from_slice(reason.as_bytes());
            answer
        }
    }
}

fn dispatch(line: &[u8]) -> Answer {
    if line.len() > MAX_LINE {
        return Err("line too long");
    }
    let fields = split(line);
    let args = &fields[1..];
    match fields[0] {
        b"sha256" => ciphers::sha256_digest(args),
        b"sha384" => ciphers::sha384_digest(args),
        b"sha512" => ciphers::sha512_digest(args),
        b"chacha20" => ciphers::chacha20(args),
        b"poly1305" => ciphers::poly1305(args),
        b"aead-seal" => ciphers::aead_seal(args),
        b"aead-open" => ciphers::aead_open(args),
        b"x25519" => ciphers::x25519_shared(args),
        b"hmac-sha256" => keys::hmac_sha256(args),
        b"hmac-verify" => keys::hmac_verify(args),
        b"hkdf-extract" => keys::hkdf_extract(args),
        b"hkdf-expand" => keys::hkdf_expand(args),
        b"hkdf-expand-label" => keys::hkdf_expand_label(args),
        b"pbkdf2" => keys::pbkdf2(args),
        b"ct-equal" => keys::ct_equal(args),
        b"ct-is-zero" => keys::ct_is_zero(args),
        b"base64-encode" => text::base64_encode(args),
        b"base64-decode" => text::base64_decode(args),
        b"base64url-encode" => text::base64url_encode(args),
        b"base64url-decode" => text::base64url_decode(args),
        b"hex-encode" => text::hex_encode(args),
        b"hex-decode" => text::hex_decode(args),
        b"utf8-validate" => text::utf8_validate(args),
        b"json-parse-print" => text::json_parse_print(args),
        _ => Err("unknown request"),
    }
}

/// The fields between single spaces. There is always at least one.
fn split(line: &[u8]) -> Vec<&[u8]> {
    let mut fields = Vec::new();
    let mut start = 0;
    for i in 0..line.len() {
        if line[i] == b' ' {
            fields.push(&line[start..i]);
            start = i + 1;
        }
    }
    fields.push(&line[start..]);
    fields
}

/// A byte string field: lowercase hex, or `-` when empty.
pub fn bytes(field: &[u8]) -> Result<Vec<u8>, &'static str> {
    if field == b"-" {
        return Ok(Vec::new());
    }
    if field.is_empty() {
        return Err("empty field");
    }
    hex::decode(field).ok_or("bad hex")
}

/// A byte string field of exactly `N` bytes.
pub fn block<const N: usize>(field: &[u8]) -> Result<[u8; N], &'static str> {
    let bytes = bytes(field)?;
    if bytes.len() != N {
        return Err("wrong length");
    }
    let mut block = [0; N];
    for i in 0..N {
        block[i] = bytes[i];
    }
    Ok(block)
}

/// A decimal number that fits in 32 bits.
pub fn number(field: &[u8]) -> Result<u32, &'static str> {
    if field.is_empty() {
        return Err("bad number");
    }
    let mut value: u64 = 0;
    for &digit in field {
        if !digit.is_ascii_digit() {
            return Err("bad number");
        }
        value = 10 * value + (digit - b'0') as u64;
        if value > 0xffff_ffff {
            return Err("number too large");
        }
    }
    Ok(value as u32)
}

pub fn hexed(bytes: &[u8]) -> Vec<u8> {
    if bytes.is_empty() { b"-".to_vec() } else { hex::encode(bytes) }
}

pub fn hexed_or_none(bytes: Option<Vec<u8>>) -> Vec<u8> {
    match bytes {
        Some(bytes) => hexed(&bytes),
        None => b"none".to_vec(),
    }
}
