//! Requests for the text crates: base64, hex, utf8 and json.

use crate::requests::{ARITY, Answer, Stop, accept_if, bytes, hexed, hexed_or};

const JSON_MAX_DEPTH: usize = 128;
const JSON_MAX_SIZE: usize = 1024 * 1024;

pub fn base64_encode(args: &[&[u8]]) -> Answer {
    let [data] = args else { return Err(ARITY) };
    Ok(hexed(&base64::encode(&bytes(data)?)))
}

pub fn base64_decode(args: &[&[u8]]) -> Answer {
    let [text] = args else { return Err(ARITY) };
    hexed_or(base64::decode(&bytes(text)?), "not-base64")
}

pub fn base64url_encode(args: &[&[u8]]) -> Answer {
    let [data] = args else { return Err(ARITY) };
    Ok(hexed(&base64::encode_url_nopad(&bytes(data)?)))
}

pub fn base64url_decode(args: &[&[u8]]) -> Answer {
    let [text] = args else { return Err(ARITY) };
    hexed_or(base64::decode_url_nopad(&bytes(text)?), "not-base64url")
}

pub fn hex_encode(args: &[&[u8]]) -> Answer {
    let [data] = args else { return Err(ARITY) };
    Ok(hexed(&hex::encode(&bytes(data)?)))
}

pub fn hex_decode(args: &[&[u8]]) -> Answer {
    let [text] = args else { return Err(ARITY) };
    hexed_or(hex::decode(&bytes(text)?), "not-hex")
}

pub fn utf8_validate(args: &[&[u8]]) -> Answer {
    let [data] = args else { return Err(ARITY) };
    accept_if(utf8::validate(&bytes(data)?), b"ok", "not-utf8")
}

pub fn json_parse_print(args: &[&[u8]]) -> Answer {
    let [text] = args else { return Err(ARITY) };
    let limits = json::Limits { max_depth: JSON_MAX_DEPTH, max_size: JSON_MAX_SIZE };
    match json::parse(&bytes(text)?, limits) {
        Ok(value) => {
            let mut out = Vec::new();
            json::print(&value, &mut out);
            Ok(hexed(&out))
        }
        Err(json::Error::DepthLimit) => Err(Stop::Refused("depth-limit")),
        Err(json::Error::SizeLimit) => Err(Stop::Refused("size-limit")),
        Err(json::Error::InvalidSyntax) => Err(Stop::Refused("invalid-syntax")),
        Err(json::Error::DuplicateKey) => Err(Stop::Refused("duplicate-key")),
    }
}
