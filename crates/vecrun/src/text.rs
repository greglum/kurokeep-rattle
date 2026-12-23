//! Requests for the text crates: base64, hex, utf8 and json.

use crate::requests::{ARITY, Answer, bytes, hexed, hexed_or_none};

const JSON_MAX_DEPTH: usize = 128;
const JSON_MAX_SIZE: usize = 1024 * 1024;

pub fn base64_encode(args: &[&[u8]]) -> Answer {
    let [data] = args else { return Err(ARITY) };
    Ok(hexed(&base64::encode(&bytes(data)?)))
}

pub fn base64_decode(args: &[&[u8]]) -> Answer {
    let [text] = args else { return Err(ARITY) };
    Ok(hexed_or_none(base64::decode(&bytes(text)?)))
}

pub fn base64url_encode(args: &[&[u8]]) -> Answer {
    let [data] = args else { return Err(ARITY) };
    Ok(hexed(&base64::encode_url_nopad(&bytes(data)?)))
}

pub fn base64url_decode(args: &[&[u8]]) -> Answer {
    let [text] = args else { return Err(ARITY) };
    Ok(hexed_or_none(base64::decode_url_nopad(&bytes(text)?)))
}

pub fn hex_encode(args: &[&[u8]]) -> Answer {
    let [data] = args else { return Err(ARITY) };
    Ok(hexed(&hex::encode(&bytes(data)?)))
}

pub fn hex_decode(args: &[&[u8]]) -> Answer {
    let [text] = args else { return Err(ARITY) };
    Ok(hexed_or_none(hex::decode(&bytes(text)?)))
}

pub fn utf8_validate(args: &[&[u8]]) -> Answer {
    let [data] = args else { return Err(ARITY) };
    let verdict: &[u8] = if utf8::validate(&bytes(data)?) { b"ok" } else { b"bad" };
    Ok(verdict.to_vec())
}

pub fn json_parse_print(args: &[&[u8]]) -> Answer {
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
