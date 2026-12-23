//! Requests for signature verification and key agreement on P-384 (crate `p384`).

use crate::requests::{ARITY, Answer, Stop, accept_if, block, bytes, hexed, hexed_or};

const SIGNATURE: &str = "signature";
const SIGNATURE_LENGTH: &str = "signature-length";

/// r and s, 48 bytes each, from their 96 bytes in a row.
fn pair(signature: &[u8; 96]) -> ([u8; 48], [u8; 48]) {
    let mut r = [0; 48];
    let mut s = [0; 48];
    for i in 0..48 {
        r[i] = signature[i];
        s[i] = signature[48 + i];
    }
    (r, s)
}

pub fn verify_message(args: &[&[u8]]) -> Answer {
    let [public, message, signature] = args else { return Err(ARITY) };
    let (public, message) = (bytes(public)?, bytes(message)?);
    let (r, s) = pair(&block::<96>(signature, SIGNATURE_LENGTH)?);
    accept_if(p384::verify_message(&public, &message, &r, &s), b"ok", SIGNATURE)
}

/// The digest goes to the crate whole, whatever its length: the crate takes the leftmost 384 bits.
pub fn verify_digest(args: &[&[u8]]) -> Answer {
    let [public, digest, signature] = args else { return Err(ARITY) };
    let (public, digest) = (bytes(public)?, bytes(digest)?);
    let (r, s) = pair(&block::<96>(signature, SIGNATURE_LENGTH)?);
    accept_if(p384::verify(&public, &digest, &r, &s), b"ok", SIGNATURE)
}

/// A magnitude of at most 48 bytes, with zeros before it up to 48.
fn padded(number: &[u8]) -> Result<[u8; 48], Stop> {
    if number.len() > 48 {
        return Err(Stop::Refused("integer-too-long"));
    }
    let mut out = [0; 48];
    for i in 0..number.len() {
        out[48 - number.len() + i] = number[i];
    }
    Ok(out)
}

/// A signature as TLS and certificates carry it: DER ECDSA-Sig-Value.
pub fn verify_der(args: &[&[u8]]) -> Answer {
    let [public, message, signature] = args else { return Err(ARITY) };
    let (public, message, signature) = (bytes(public)?, bytes(message)?, bytes(signature)?);
    let Some((r, s)) = der::two_integers(&signature) else { return Err(Stop::Refused("der")) };
    let (r, s) = (padded(r)?, padded(s)?);
    accept_if(p384::verify_message(&public, &message, &r, &s), b"ok", SIGNATURE)
}

pub fn ecdh(args: &[&[u8]]) -> Answer {
    let [private, peer] = args else { return Err(ARITY) };
    let private = block::<48>(private, "key-length")?;
    match p384::ecdh(&private, &bytes(peer)?) {
        Some(shared) => Ok(hexed(&shared)),
        None => Err(Stop::Refused("point")),
    }
}

/// Appends the 48 bytes of a number that is held as six words, the lowest first.
fn append_number(out: &mut Vec<u8>, words: (u64, u64, u64, u64, u64, u64)) {
    out.extend_from_slice(&words.5.to_be_bytes());
    out.extend_from_slice(&words.4.to_be_bytes());
    out.extend_from_slice(&words.3.to_be_bytes());
    out.extend_from_slice(&words.2.to_be_bytes());
    out.extend_from_slice(&words.1.to_be_bytes());
    out.extend_from_slice(&words.0.to_be_bytes());
}

/// The answer is the two coordinates, x and then y.
pub fn decode_point(args: &[&[u8]]) -> Answer {
    let [point] = args else { return Err(ARITY) };
    let coordinates = p384::decode_point(&bytes(point)?).map(|(x, y)| {
        let mut out = Vec::new();
        append_number(&mut out, x);
        append_number(&mut out, y);
        out
    });
    hexed_or(coordinates, "point")
}
