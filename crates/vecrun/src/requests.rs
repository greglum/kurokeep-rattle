//! The line protocol: one handler per request. The crate's README describes it.

use crate::guard;

const MAX_LINE: usize = 4 * 1024 * 1024;
const JSON_MAX_DEPTH: usize = 128;
const JSON_MAX_SIZE: usize = 1024 * 1024;

type Answer = Result<Vec<u8>, &'static str>;

const ARITY: &str = "wrong number of fields";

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
        b"sha256" => sha256_digest(args),
        b"chacha20" => chacha20(args),
        b"poly1305" => poly1305(args),
        b"aead-seal" => aead_seal(args),
        b"aead-open" => aead_open(args),
        b"x25519" => x25519_shared(args),
        b"base64-encode" => base64_encode(args),
        b"base64-decode" => base64_decode(args),
        b"hex-encode" => hex_encode(args),
        b"hex-decode" => hex_decode(args),
        b"utf8-validate" => utf8_validate(args),
        b"json-parse-print" => json_parse_print(args),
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
fn bytes(field: &[u8]) -> Result<Vec<u8>, &'static str> {
    if field == b"-" {
        return Ok(Vec::new());
    }
    if field.is_empty() {
        return Err("empty field");
    }
    hex::decode(field).ok_or("bad hex")
}

/// A byte string field of exactly `N` bytes.
fn block<const N: usize>(field: &[u8]) -> Result<[u8; N], &'static str> {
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
fn number(field: &[u8]) -> Result<u32, &'static str> {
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

fn hexed(bytes: &[u8]) -> Vec<u8> {
    if bytes.is_empty() { b"-".to_vec() } else { hex::encode(bytes) }
}

fn hexed_or_none(bytes: Option<Vec<u8>>) -> Vec<u8> {
    match bytes {
        Some(bytes) => hexed(&bytes),
        None => b"none".to_vec(),
    }
}

fn sha256_digest(args: &[&[u8]]) -> Answer {
    let [message] = args else { return Err(ARITY) };
    Ok(hexed(&sha256::digest(&bytes(message)?)))
}

fn chacha20(args: &[&[u8]]) -> Answer {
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

fn poly1305(args: &[&[u8]]) -> Answer {
    let [key, message] = args else { return Err(ARITY) };
    let key = block::<32>(key)?;
    Ok(hexed(&chacha20poly1305::poly1305(&key, &bytes(message)?)))
}

fn aead_seal(args: &[&[u8]]) -> Answer {
    let [key, nonce, aad, plaintext] = args else { return Err(ARITY) };
    let key = block::<32>(key)?;
    let nonce = block::<12>(nonce)?;
    match guard::seal(&key, &nonce, &bytes(aad)?, &bytes(plaintext)?) {
        Some(sealed) => Ok(hexed(&sealed)),
        None => Err("plaintext too long"),
    }
}

fn aead_open(args: &[&[u8]]) -> Answer {
    let [key, nonce, aad, sealed] = args else { return Err(ARITY) };
    let key = block::<32>(key)?;
    let nonce = block::<12>(nonce)?;
    Ok(hexed_or_none(guard::open(&key, &nonce, &bytes(aad)?, &bytes(sealed)?)))
}

fn x25519_shared(args: &[&[u8]]) -> Answer {
    let [scalar, u] = args else { return Err(ARITY) };
    let scalar = block::<32>(scalar)?;
    let u = block::<32>(u)?;
    Ok(hexed(&x25519::x25519(&scalar, &u)))
}

fn base64_encode(args: &[&[u8]]) -> Answer {
    let [data] = args else { return Err(ARITY) };
    Ok(hexed(&base64::encode(&bytes(data)?)))
}

fn base64_decode(args: &[&[u8]]) -> Answer {
    let [text] = args else { return Err(ARITY) };
    Ok(hexed_or_none(base64::decode(&bytes(text)?)))
}

fn hex_encode(args: &[&[u8]]) -> Answer {
    let [data] = args else { return Err(ARITY) };
    Ok(hexed(&hex::encode(&bytes(data)?)))
}

fn hex_decode(args: &[&[u8]]) -> Answer {
    let [text] = args else { return Err(ARITY) };
    Ok(hexed_or_none(hex::decode(&bytes(text)?)))
}

fn utf8_validate(args: &[&[u8]]) -> Answer {
    let [data] = args else { return Err(ARITY) };
    let verdict: &[u8] = if utf8::validate(&bytes(data)?) { b"ok" } else { b"bad" };
    Ok(verdict.to_vec())
}

fn json_parse_print(args: &[&[u8]]) -> Answer {
    let [text] = args else { return Err(ARITY) };
    let limits = json::Limits { max_depth: JSON_MAX_DEPTH, max_size: JSON_MAX_SIZE };
    let printed = match json::parse(&bytes(text)?, limits) {
        Ok(value) => {
            let mut out = Vec::new();
            json::print(&value, &mut out);
            Some(out)
        }
        Err(_) => None,
    };
    Ok(hexed_or_none(printed))
}
