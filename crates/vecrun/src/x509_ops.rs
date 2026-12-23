//! Requests for certificates and chains (crate `x509`). A refusal that comes from reading a
//! certificate names its place, `child:`, `issuer:`, `certificate:`, `leaf:`, `intermediate:` or
//! `anchor:`, before the crate's `Error`. A refused chain is named by the crate's `ChainError`.

use crate::requests::{ARITY, Answer, Stop, accept_if, bytes, hexed, number};
use x509::{Certificate, ChainError, Error, GeneralName, PublicKey, ServerName};

fn error_name(error: Error) -> &'static str {
    match error {
        Error::Malformed => "Malformed",
        Error::UnsupportedVersion => "UnsupportedVersion",
        Error::AlgorithmMismatch => "AlgorithmMismatch",
        Error::UnsupportedKey => "UnsupportedKey",
        Error::BadExtension => "BadExtension",
        Error::DuplicateExtension => "DuplicateExtension",
        Error::UnknownCriticalExtension => "UnknownCriticalExtension",
        Error::UnsupportedAlgorithm => "UnsupportedAlgorithm",
        Error::UnsupportedParameters => "UnsupportedParameters",
        Error::EmptyName => "EmptyName",
    }
}

fn chain_name(error: ChainError) -> &'static str {
    match error {
        ChainError::TooLong => "TooLong",
        ChainError::NotYetValid => "NotYetValid",
        ChainError::Expired => "Expired",
        ChainError::NameConstraints => "NameConstraints",
        ChainError::LeafIsAuthority => "LeafIsAuthority",
        ChainError::WrongUsage => "WrongUsage",
        ChainError::WrongPurpose => "WrongPurpose",
        ChainError::WrongName => "WrongName",
        ChainError::BadKey => "BadKey",
        ChainError::IssuerMismatch => "IssuerMismatch",
        ChainError::NotAuthority => "NotAuthority",
        ChainError::PathTooLong => "PathTooLong",
        ChainError::UnknownAlgorithm => "UnknownAlgorithm",
        ChainError::UnsupportedParameters => "UnsupportedParameters",
        ChainError::BadSignature => "BadSignature",
        ChainError::UntrustedRoot => "UntrustedRoot",
        ChainError::ConstrainedAnchor => "ConstrainedAnchor",
    }
}

fn read<'a>(der: &'a [u8], place: &'static str) -> Result<Certificate<'a>, Stop> {
    match x509::parse_certificate(der) {
        Ok(certificate) => Ok(certificate),
        Err(error) => Err(Stop::RefusedAt(place, error_name(error))),
    }
}

fn decimal(out: &mut Vec<u8>, value: u64) {
    let mut digits = Vec::new();
    let mut rest = value;
    loop {
        digits.push(b'0' + (rest % 10) as u8);
        rest /= 10;
        if rest == 0 {
            break;
        }
    }
    for i in 0..digits.len() {
        out.push(digits[digits.len() - 1 - i]);
    }
}

/// Seconds since 1970, from the crate's count since the year 0.
fn moment(out: &mut Vec<u8>, seconds: u64) {
    if seconds >= der::UNIX_EPOCH {
        decimal(out, seconds - der::UNIX_EPOCH);
    } else {
        out.push(b'-');
        decimal(out, der::UNIX_EPOCH - seconds);
    }
}

fn hex_field(out: &mut Vec<u8>, name: &str, value: &[u8]) {
    out.extend_from_slice(name.as_bytes());
    out.extend_from_slice(&hexed(value));
}

/// The items as hex with commas between, or `-` for none.
fn list_field(out: &mut Vec<u8>, name: &str, items: &[&[u8]]) {
    out.extend_from_slice(name.as_bytes());
    if items.is_empty() {
        out.push(b'-');
    }
    for i in 0..items.len() {
        if i > 0 {
            out.push(b',');
        }
        out.extend_from_slice(&hexed(items[i]));
    }
}

fn report(certificate: &Certificate) -> Vec<u8> {
    let body = &certificate.body;
    let extensions = &certificate.extensions;
    let mut out = Vec::new();
    hex_field(&mut out, "serial=", body.serial);
    out.extend_from_slice(b" from=");
    moment(&mut out, body.not_before);
    out.extend_from_slice(b" to=");
    moment(&mut out, body.not_after);
    hex_field(&mut out, " subject=", body.subject);
    hex_field(&mut out, " issuer=", body.issuer);
    out.extend_from_slice(match body.key {
        PublicKey::Rsa { .. } => b" key=rsa",
        PublicKey::P256 { .. } => b" key=p256",
        PublicKey::P384 { .. } => b" key=p384",
        PublicKey::Ed25519 { .. } => b" key=ed25519",
    });
    let mut dns: Vec<&[u8]> = Vec::new();
    let mut addresses: Vec<&[u8]> = Vec::new();
    let mut others: u64 = 0;
    if let Some(names) = &extensions.names {
        for i in 0..names.len() {
            match names[i] {
                GeneralName::Dns { name } => dns.push(name),
                GeneralName::Ip { address } => addresses.push(address),
                GeneralName::Other { .. } => others += 1,
            }
        }
    }
    out.extend_from_slice(if extensions.names.is_some() { b" names=yes" } else { b" names=-" });
    list_field(&mut out, " dns=", &dns);
    list_field(&mut out, " ip=", &addresses);
    out.extend_from_slice(b" other=");
    decimal(&mut out, others);
    match extensions.basic {
        Some(basic) => {
            out.extend_from_slice(if basic.ca { b" ca=true" } else { b" ca=false" });
            out.extend_from_slice(b" pathlen=");
            match basic.path_len {
                Some(length) => decimal(&mut out, length as u64),
                None => out.push(b'-'),
            }
        }
        None => out.extend_from_slice(b" ca=- pathlen=-"),
    }
    match extensions.key_usage {
        Some(bits) => hex_field(&mut out, " usage=", &bits.to_be_bytes()),
        None => out.extend_from_slice(b" usage=-"),
    }
    match &extensions.purposes {
        Some(purposes) => list_field(&mut out, " eku=", purposes),
        None => out.extend_from_slice(b" eku=-"),
    }
    out
}

pub fn parse(args: &[&[u8]]) -> Answer {
    let [der] = args else { return Err(ARITY) };
    let der = bytes(der)?;
    let certificate = read(&der, "certificate")?;
    Ok(report(&certificate))
}

/// Whether the key of the second certificate signed the first. Nothing else of the two is compared.
pub fn verify(args: &[&[u8]]) -> Answer {
    let [child, issuer] = args else { return Err(ARITY) };
    let (child, issuer) = (bytes(child)?, bytes(issuer)?);
    let child = read(&child, "child")?;
    let issuer = read(&issuer, "issuer")?;
    accept_if(x509::verify_signed_by(&child, issuer.body.key), b"ok", "signature")
}

pub fn host_name(args: &[&[u8]]) -> Answer {
    let [name] = args else { return Err(ARITY) };
    accept_if(x509::is_host_name(&bytes(name)?), b"true", "not-a-host-name")
}

pub fn match_dns(args: &[&[u8]]) -> Answer {
    let [der, name] = args else { return Err(ARITY) };
    let (der, name) = (bytes(der)?, bytes(name)?);
    let certificate = read(&der, "certificate")?;
    accept_if(x509::matches_dns_name(&certificate, &name), b"true", "no-match")
}

pub fn match_ip(args: &[&[u8]]) -> Answer {
    let [der, address] = args else { return Err(ARITY) };
    let (der, address) = (bytes(der)?, bytes(address)?);
    let certificate = read(&der, "certificate")?;
    accept_if(x509::matches_ip_address(&certificate, &address), b"true", "no-match")
}

/// `<now> <most> dns|ip <name> <count> <leaf> <count intermediates> <anchors>`. An anchor that
/// cannot be read is left out, as a store of anchors would be loaded; if then no anchor signed the
/// chain, the answer says why one was left out.
pub fn chain(args: &[&[u8]]) -> Answer {
    if args.len() < 6 {
        return Err(ARITY);
    }
    let now = number(args[0])? as u64;
    let most = number(args[1])? as usize;
    let name = bytes(args[3])?;
    let server = if args[2] == b"dns" {
        ServerName::Host { name: &name }
    } else if args[2] == b"ip" {
        ServerName::Address { bytes: &name }
    } else {
        return Err(Stop::Protocol("unknown server kind"));
    };
    let count = number(args[4])? as usize;
    if count > args.len() - 6 {
        return Err(ARITY);
    }
    let mut ders = Vec::new();
    for i in 5..args.len() {
        ders.push(bytes(args[i])?);
    }
    let leaf = read(&ders[0], "leaf")?;
    let mut intermediates = Vec::new();
    for i in 1..count + 1 {
        intermediates.push(read(&ders[i], "intermediate")?);
    }
    let mut anchors = Vec::new();
    let mut unread = None;
    for i in count + 1..ders.len() {
        match x509::parse_certificate(&ders[i]) {
            Ok(certificate) => anchors.push(x509::anchor_of(&certificate)),
            Err(error) => unread = Some(error),
        }
    }
    match x509::validate_chain(&leaf, &intermediates, &anchors, now, server, most) {
        Ok(()) => Ok(b"ok".to_vec()),
        Err(ChainError::UntrustedRoot) => match unread {
            Some(error) => Err(Stop::RefusedAt("anchor", error_name(error))),
            None => Err(Stop::Refused(chain_name(ChainError::UntrustedRoot))),
        },
        Err(error) => Err(Stop::Refused(chain_name(error))),
    }
}
