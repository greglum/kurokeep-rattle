//! Requests for signature verification and P-256 key agreement (crates `ed25519`, `p256` and `rsa`),
//! and for the SEQUENCE of two INTEGERs that `der` reads.

use crate::requests::{ARITY, Answer, Stop, accept_if, block, bytes, hexed, hexed_or};

const SIGNATURE: &str = "signature";
const SIGNATURE_LENGTH: &str = "signature-length";

fn ed25519_parts(args: &[&[u8]]) -> Result<([u8; 32], Vec<u8>, [u8; 64]), Stop> {
    let [public, message, signature] = args else { return Err(ARITY) };
    let public = block::<32>(public, "key-length")?;
    let message = bytes(message)?;
    let signature = block::<64>(signature, SIGNATURE_LENGTH)?;
    Ok((public, message, signature))
}

pub fn ed25519_verify(args: &[&[u8]]) -> Answer {
    let (public, message, signature) = ed25519_parts(args)?;
    accept_if(ed25519::verify(&public, &message, &signature), b"ok", SIGNATURE)
}

pub fn ed25519_verify_strict(args: &[&[u8]]) -> Answer {
    let (public, message, signature) = ed25519_parts(args)?;
    accept_if(ed25519::verify_strict(&public, &message, &signature), b"ok", SIGNATURE)
}

/// r and s, 32 bytes each, from their 64 bytes in a row.
fn pair(signature: &[u8; 64]) -> ([u8; 32], [u8; 32]) {
    let mut r = [0; 32];
    let mut s = [0; 32];
    for i in 0..32 {
        r[i] = signature[i];
        s[i] = signature[32 + i];
    }
    (r, s)
}

pub fn p256_verify_message(args: &[&[u8]]) -> Answer {
    let [public, message, signature] = args else { return Err(ARITY) };
    let (public, message) = (bytes(public)?, bytes(message)?);
    let (r, s) = pair(&block::<64>(signature, SIGNATURE_LENGTH)?);
    accept_if(p256::verify_message(&public, &message, &r, &s), b"ok", SIGNATURE)
}

pub fn p256_verify_digest(args: &[&[u8]]) -> Answer {
    let [public, digest, signature] = args else { return Err(ARITY) };
    let public = bytes(public)?;
    let digest = block::<32>(digest, "digest-length")?;
    let (r, s) = pair(&block::<64>(signature, SIGNATURE_LENGTH)?);
    accept_if(p256::verify(&public, &digest, &r, &s), b"ok", SIGNATURE)
}

/// A magnitude of at most 32 bytes, with zeros before it up to 32.
fn padded(number: &[u8]) -> Result<[u8; 32], Stop> {
    if number.len() > 32 {
        return Err(Stop::Refused("integer-too-long"));
    }
    let mut out = [0; 32];
    for i in 0..number.len() {
        out[32 - number.len() + i] = number[i];
    }
    Ok(out)
}

/// A signature as TLS and certificates carry it: DER ECDSA-Sig-Value.
pub fn p256_verify_der(args: &[&[u8]]) -> Answer {
    let [public, message, signature] = args else { return Err(ARITY) };
    let (public, message, signature) = (bytes(public)?, bytes(message)?, bytes(signature)?);
    let Some((r, s)) = der::two_integers(&signature) else { return Err(Stop::Refused("der")) };
    let (r, s) = (padded(r)?, padded(s)?);
    accept_if(p256::verify_message(&public, &message, &r, &s), b"ok", SIGNATURE)
}

pub fn p256_ecdh(args: &[&[u8]]) -> Answer {
    let [private, peer] = args else { return Err(ARITY) };
    let private = block::<32>(private, "key-length")?;
    let shared = p256::ecdh(&private, &bytes(peer)?);
    match shared {
        Some(shared) => Ok(hexed(&shared)),
        None => Err(Stop::Refused("point")),
    }
}

/// Appends the 32 bytes of a number that is held as four words, the lowest first.
fn append_number(out: &mut Vec<u8>, words: (u64, u64, u64, u64)) {
    out.extend_from_slice(&words.3.to_be_bytes());
    out.extend_from_slice(&words.2.to_be_bytes());
    out.extend_from_slice(&words.1.to_be_bytes());
    out.extend_from_slice(&words.0.to_be_bytes());
}

/// The answer is the two coordinates, x and then y.
pub fn p256_decode_point(args: &[&[u8]]) -> Answer {
    let [point] = args else { return Err(ARITY) };
    let coordinates = p256::decode_point(&bytes(point)?).map(|(x, y)| {
        let mut out = Vec::new();
        append_number(&mut out, x);
        append_number(&mut out, y);
        out
    });
    hexed_or(coordinates, "point")
}

fn hash_named(name: &[u8]) -> Result<rsa::HashAlg, Stop> {
    match name {
        b"sha256" => Ok(rsa::HashAlg::Sha256),
        b"sha384" => Ok(rsa::HashAlg::Sha384),
        b"sha512" => Ok(rsa::HashAlg::Sha512),
        _ => Err(Stop::Protocol("unknown hash")),
    }
}

pub fn rsa_pkcs1v15_verify(args: &[&[u8]]) -> Answer {
    let [hash, n, e, message, signature] = args else { return Err(ARITY) };
    let hash = hash_named(hash)?;
    let (n, e) = (bytes(n)?, bytes(e)?);
    let (message, signature) = (bytes(message)?, bytes(signature)?);
    let good = rsa::verify_pkcs1_v15(&n, &e, hash, &message, &signature);
    accept_if(good, b"ok", SIGNATURE)
}

pub fn rsa_pss_verify(args: &[&[u8]]) -> Answer {
    let [hash, n, e, message, signature] = args else { return Err(ARITY) };
    let hash = hash_named(hash)?;
    let (n, e) = (bytes(n)?, bytes(e)?);
    let (message, signature) = (bytes(message)?, bytes(signature)?);
    let good = rsa::verify_pss(&n, &e, hash, &message, &signature);
    accept_if(good, b"ok", SIGNATURE)
}

/// The answer is the two magnitudes, with a space between them.
pub fn der_two_integers(args: &[&[u8]]) -> Answer {
    let [input] = args else { return Err(ARITY) };
    let input = bytes(input)?;
    let Some((first, second)) = der::two_integers(&input) else { return Err(Stop::Refused("der")) };
    let mut out = hexed(first);
    out.push(b' ');
    out.extend_from_slice(&hexed(second));
    Ok(out)
}
