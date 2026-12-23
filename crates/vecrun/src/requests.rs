//! The line protocol: parsing of fields, and the table of requests. The handlers are in
//! `aes`, `ciphers`, `keys`, `p384_ops`, `signatures`, `text` and `x509_ops`. The crate's README
//! describes the protocol.

use crate::{aes, ciphers, keys, p384_ops, signatures, text, x509_ops};

const MAX_LINE: usize = 4 * 1024 * 1024;

/// Why there is no value. The two must stay apart: a run expects some refusals, and no protocol
/// error.
pub enum Stop {
    /// The line is not a request that this tool understands.
    Protocol(&'static str),
    /// The request was understood and refused.
    Refused(&'static str),
    /// The same, with the part of the input that was refused: `<place>:<reason>`.
    RefusedAt(&'static str, &'static str),
}

pub type Answer = Result<Vec<u8>, Stop>;

pub const ARITY: Stop = Stop::Protocol("wrong number of fields");

type Handler = fn(&[&[u8]]) -> Answer;

/// Every request: its name, whether a function behind it can refuse an input, and its handler.
/// `list-ops` answers from this table, so the runner learns of each request that can be made.
const OPS: &[(&str, bool, Handler)] = &[
    ("sha256", false, ciphers::sha256_digest),
    ("sha384", false, ciphers::sha384_digest),
    ("sha512", false, ciphers::sha512_digest),
    ("chacha20", false, ciphers::chacha20),
    ("poly1305", false, ciphers::poly1305),
    ("aead-seal", false, ciphers::aead_seal),
    ("aead-open", true, ciphers::aead_open),
    ("x25519", false, ciphers::x25519_shared),
    ("aes128-block", false, aes::block128),
    ("aes256-block", false, aes::block256),
    ("aes-gcm-seal", false, aes::gcm_seal),
    ("aes-gcm-open", true, aes::gcm_open),
    ("hmac-sha256", false, keys::hmac_sha256),
    ("hmac-sha384", false, keys::hmac_sha384),
    ("hmac-sha512", false, keys::hmac_sha512),
    ("hmac-verify", true, keys::hmac_verify),
    ("hmac-sha384-verify", true, keys::hmac_sha384_verify),
    ("hmac-sha512-verify", true, keys::hmac_sha512_verify),
    ("hkdf-extract", false, keys::hkdf_extract),
    ("hkdf-extract384", false, keys::hkdf_extract384),
    ("hkdf-expand", true, keys::hkdf_expand),
    ("hkdf-expand384", true, keys::hkdf_expand384),
    ("hkdf-expand-label", true, keys::hkdf_expand_label),
    ("hkdf-expand-label384", true, keys::hkdf_expand_label384),
    ("pbkdf2", true, keys::pbkdf2),
    ("ct-equal", true, keys::ct_equal),
    ("ct-is-zero", true, keys::ct_is_zero),
    ("ed25519-verify", true, signatures::ed25519_verify),
    ("ed25519-verify-strict", true, signatures::ed25519_verify_strict),
    ("p256-verify-message", true, signatures::p256_verify_message),
    ("p256-verify-digest", true, signatures::p256_verify_digest),
    ("p256-verify-der", true, signatures::p256_verify_der),
    ("p256-ecdh", true, signatures::p256_ecdh),
    ("p256-decode-point", true, signatures::p256_decode_point),
    ("p384-verify-message", true, p384_ops::verify_message),
    ("p384-verify-digest", true, p384_ops::verify_digest),
    ("p384-verify-der", true, p384_ops::verify_der),
    ("p384-ecdh", true, p384_ops::ecdh),
    ("p384-decode-point", true, p384_ops::decode_point),
    ("rsa-pkcs1v15-verify", true, signatures::rsa_pkcs1v15_verify),
    ("rsa-pss-verify", true, signatures::rsa_pss_verify),
    ("der-two-integers", true, signatures::der_two_integers),
    ("x509-parse", true, x509_ops::parse),
    ("x509-anchor", true, x509_ops::anchor),
    ("x509-verify", true, x509_ops::verify),
    ("x509-host-name", true, x509_ops::host_name),
    ("x509-match-dns", true, x509_ops::match_dns),
    ("x509-match-ip", true, x509_ops::match_ip),
    ("x509-suffix-rules", false, x509_ops::suffix_rules),
    ("x509-chain", true, x509_ops::chain),
    ("base64-encode", false, text::base64_encode),
    ("base64-decode", true, text::base64_decode),
    ("base64url-encode", false, text::base64url_encode),
    ("base64url-decode", true, text::base64url_decode),
    ("hex-encode", false, text::hex_encode),
    ("hex-decode", true, text::hex_decode),
    ("utf8-validate", true, text::utf8_validate),
    ("json-parse-print", true, text::json_parse_print),
];

pub fn answer(line: &[u8]) -> Vec<u8> {
    match dispatch(line) {
        Ok(answer) => answer,
        Err(Stop::Protocol(reason)) => prefixed(b"protocol-error ", reason),
        Err(Stop::Refused(reason)) => prefixed(b"refused ", reason),
        Err(Stop::RefusedAt(place, reason)) => {
            let mut answer = prefixed(b"refused ", place);
            answer.push(b':');
            answer.extend_from_slice(reason.as_bytes());
            answer
        }
    }
}

fn prefixed(word: &[u8], reason: &str) -> Vec<u8> {
    let mut answer = word.to_vec();
    answer.extend_from_slice(reason.as_bytes());
    answer
}

fn dispatch(line: &[u8]) -> Answer {
    if line.len() > MAX_LINE {
        return Err(Stop::Protocol("line too long"));
    }
    let fields = split(line);
    let args = &fields[1..];
    if fields[0] == b"list-ops" {
        return list_ops(args);
    }
    for &(name, _, handler) in OPS {
        if fields[0] == name.as_bytes() {
            return handler(args);
        }
    }
    Err(Stop::Protocol("unknown request"))
}

/// `name:r` for a request that can refuse and `name:-` for one that cannot, with spaces between.
fn list_ops(args: &[&[u8]]) -> Answer {
    if !args.is_empty() {
        return Err(ARITY);
    }
    let mut out = Vec::new();
    for &(name, refuses, _) in OPS {
        if !out.is_empty() {
            out.push(b' ');
        }
        out.extend_from_slice(name.as_bytes());
        out.extend_from_slice(if refuses { b":r" } else { b":-" });
    }
    Ok(out)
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
pub fn bytes(field: &[u8]) -> Result<Vec<u8>, Stop> {
    if field == b"-" {
        return Ok(Vec::new());
    }
    if field.is_empty() {
        return Err(Stop::Protocol("empty field"));
    }
    match hex::decode(field) {
        Some(bytes) => Ok(bytes),
        None => Err(Stop::Protocol("bad hex")),
    }
}

/// A byte string field of exactly `N` bytes. The functions that take one have no room for another
/// length, so another length is refused here, with the reason given.
pub fn block<const N: usize>(field: &[u8], reason: &'static str) -> Result<[u8; N], Stop> {
    let bytes = bytes(field)?;
    if bytes.len() != N {
        return Err(Stop::Refused(reason));
    }
    let mut block = [0; N];
    for i in 0..N {
        block[i] = bytes[i];
    }
    Ok(block)
}

/// A decimal number that fits in 32 bits.
pub fn number(field: &[u8]) -> Result<u32, Stop> {
    if field.is_empty() {
        return Err(Stop::Protocol("bad number"));
    }
    let mut value: u64 = 0;
    for &digit in field {
        if !digit.is_ascii_digit() {
            return Err(Stop::Protocol("bad number"));
        }
        value = 10 * value + (digit - b'0') as u64;
        if value > 0xffff_ffff {
            return Err(Stop::Protocol("number too large"));
        }
    }
    Ok(value as u32)
}

pub fn hexed(bytes: &[u8]) -> Vec<u8> {
    if bytes.is_empty() { b"-".to_vec() } else { hex::encode(bytes) }
}

/// The bytes as hex, or a refusal with this reason.
pub fn hexed_or(bytes: Option<Vec<u8>>, reason: &'static str) -> Answer {
    match bytes {
        Some(bytes) => Ok(hexed(&bytes)),
        None => Err(Stop::Refused(reason)),
    }
}

/// `yes`, or a refusal with this reason.
pub fn accept_if(holds: bool, yes: &[u8], reason: &'static str) -> Answer {
    if holds { Ok(yes.to_vec()) } else { Err(Stop::Refused(reason)) }
}
