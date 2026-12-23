//! Requests for certificates and chains (crate `x509`). A refusal that comes from reading a
//! certificate names its place, `child:`, `issuer:`, `certificate:`, `leaf:`, `intermediate:` or
//! `anchor:`, before the crate's `Error`. A refused chain is named by the crate's `ChainError`.

use crate::requests::{ARITY, Answer, Stop, accept_if, bytes, hexed, number};
use x509::{Certificate, ChainError, Error, GeneralName, LeafPurpose, Policy, PublicKey, ServerName, UNIX_EPOCH};

fn error_name(error: Error) -> &'static str {
    match error {
        Error::TooLarge => "TooLarge",
        Error::Malformed => "Malformed",
        Error::UnsupportedVersion => "UnsupportedVersion",
        Error::AlgorithmMismatch => "AlgorithmMismatch",
        Error::UnsupportedKey => "UnsupportedKey",
        Error::BadExtension => "BadExtension",
        Error::DuplicateExtension => "DuplicateExtension",
        Error::UnknownCriticalExtension => "UnknownCriticalExtension",
        Error::UnsupportedAlgorithm => "UnsupportedAlgorithm",
        Error::UnsupportedParameters => "UnsupportedParameters",
        Error::NotCritical => "NotCritical",
        Error::EmptyName => "EmptyName",
        Error::AnchorNotAuthority => "AnchorNotAuthority",
    }
}

fn chain_name(error: ChainError) -> &'static str {
    match error {
        ChainError::TooLong => "TooLong",
        ChainError::NotYetValid => "NotYetValid",
        ChainError::Expired => "Expired",
        ChainError::LifetimeTooLong => "LifetimeTooLong",
        ChainError::NameConstraints => "NameConstraints",
        ChainError::ForbiddenName => "ForbiddenName",
        ChainError::UnsupportedConstraints => "UnsupportedConstraints",
        ChainError::TooMuchWork => "TooMuchWork",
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
        ChainError::AnchorNotYetValid => "AnchorNotYetValid",
        ChainError::AnchorExpired => "AnchorExpired",
        ChainError::AnchorPurpose => "AnchorPurpose",
        ChainError::AnchorPathTooLong => "AnchorPathTooLong",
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
    if seconds >= UNIX_EPOCH {
        decimal(out, seconds - UNIX_EPOCH);
    } else {
        out.push(b'-');
        decimal(out, UNIX_EPOCH - seconds);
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

fn key_field(out: &mut Vec<u8>, key: PublicKey) {
    out.extend_from_slice(match key {
        PublicKey::Rsa { .. } => b" key=rsa",
        PublicKey::P256 { .. } => b" key=p256",
        PublicKey::P384 { .. } => b" key=p384",
        PublicKey::Ed25519 { .. } => b" key=ed25519",
    });
}

fn path_field(out: &mut Vec<u8>, path_len: Option<u8>) {
    out.extend_from_slice(b" pathlen=");
    match path_len {
        Some(length) => decimal(out, length as u64),
        None => out.push(b'-'),
    }
}

fn dates(out: &mut Vec<u8>, not_before: u64, not_after: u64) {
    out.extend_from_slice(b" from=");
    moment(out, not_before);
    out.extend_from_slice(b" to=");
    moment(out, not_after);
}

fn report(certificate: &Certificate) -> Vec<u8> {
    let body = certificate.body();
    let extensions = certificate.extensions();
    let mut out = Vec::new();
    hex_field(&mut out, "serial=", body.serial());
    dates(&mut out, body.not_before(), body.not_after());
    hex_field(&mut out, " subject=", body.subject());
    hex_field(&mut out, " issuer=", body.issuer());
    key_field(&mut out, body.key());
    let mut dns: Vec<&[u8]> = Vec::new();
    let mut addresses: Vec<&[u8]> = Vec::new();
    let mut others: u64 = 0;
    if let Some(names) = extensions.names() {
        for i in 0..names.len() {
            match names[i] {
                GeneralName::Dns { name } => dns.push(name),
                GeneralName::Ip { address } => addresses.push(address),
                GeneralName::Other { .. } => others += 1,
            }
        }
    }
    out.extend_from_slice(if extensions.names().is_some() { b" names=yes" } else { b" names=-" });
    list_field(&mut out, " dns=", &dns);
    list_field(&mut out, " ip=", &addresses);
    out.extend_from_slice(b" other=");
    decimal(&mut out, others);
    match extensions.basic() {
        Some(basic) => {
            out.extend_from_slice(if basic.ca { b" ca=true" } else { b" ca=false" });
            path_field(&mut out, basic.path_len);
        }
        None => out.extend_from_slice(b" ca=- pathlen=-"),
    }
    match extensions.key_usage() {
        Some(bits) => hex_field(&mut out, " usage=", &bits.to_be_bytes()),
        None => out.extend_from_slice(b" usage=-"),
    }
    match extensions.purposes() {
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

/// What `parse_anchor` reads from the certificate of a root.
pub fn anchor(args: &[&[u8]]) -> Answer {
    let [der] = args else { return Err(ARITY) };
    let der = bytes(der)?;
    let anchor = match x509::parse_anchor(&der) {
        Ok(anchor) => anchor,
        Err(error) => return Err(Stop::RefusedAt("anchor", error_name(error))),
    };
    let mut out = Vec::new();
    hex_field(&mut out, "subject=", anchor.name());
    key_field(&mut out, anchor.key());
    match anchor.limits() {
        Some(limits) => {
            dates(&mut out, limits.not_before(), limits.not_after());
            out.extend_from_slice(if limits.for_servers() { b" servers=true" } else { b" servers=false" });
            path_field(&mut out, limits.path_len());
            out.extend_from_slice(b" constraints=");
            if limits.constraints_critical() {
                out.extend_from_slice(b"critical:");
            }
            match limits.name_constraints() {
                Some(value) => out.extend_from_slice(&hexed(value)),
                None => out.push(b'-'),
            }
        }
        None => out.extend_from_slice(b" limits=-"),
    }
    Ok(out)
}

/// Whether the key of the second certificate signed the first. Nothing else of the two is compared.
pub fn verify(args: &[&[u8]]) -> Answer {
    let [child, issuer] = args else { return Err(ARITY) };
    let (child, issuer) = (bytes(child)?, bytes(issuer)?);
    let child = read(&child, "child")?;
    let issuer = read(&issuer, "issuer")?;
    accept_if(x509::verify_signed_by(&child, issuer.body().key()), b"ok", "signature")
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

/// The items of a list: hex with commas between, or `-` for none.
fn items(field: &[u8]) -> Result<Vec<Vec<u8>>, Stop> {
    let mut out = Vec::new();
    if field == b"-" {
        return Ok(out);
    }
    let mut start = 0;
    for i in 0..field.len() {
        if field[i] == b',' {
            out.push(bytes(&field[start..i])?);
            start = i + 1;
        }
    }
    out.push(bytes(&field[start..])?);
    Ok(out)
}

/// `ok` if `suffix_rules` takes these, and otherwise the index of the first one that it doesn't.
pub fn suffix_rules(args: &[&[u8]]) -> Answer {
    let [field] = args else { return Err(ARITY) };
    let listed = items(field)?;
    let mut rules: Vec<&[u8]> = Vec::new();
    for i in 0..listed.len() {
        rules.push(&listed[i]);
    }
    match x509::first_bad_rule(&rules) {
        Some(index) => {
            let mut out = Vec::new();
            decimal(&mut out, index as u64);
            Ok(out)
        }
        None => accept_if(x509::suffix_rules(&rules).is_some(), b"ok", "BadSuffixRules"),
    }
}

/// The fields before the certificates.
const ASKED: usize = 11;

/// `<now> <most> required|if-present wildcards|no-wildcards <suffixes> <lifetime> <work>
/// <signatures> dns|ip <name> <count> <leaf> <count intermediates> <anchors>`. The suffixes are
/// rules of a public suffix list, the lifetime is in seconds, or `-` for no limit, the work is
/// the limit for name constraints, and the signatures are the one for the checks of signatures.
/// An anchor is read with `parse_anchor`. One that cannot be read is left out, as a store of
/// anchors would be loaded; if then no anchor signed the chain, the answer says why one was left
/// out.
pub fn chain(args: &[&[u8]]) -> Answer {
    if args.len() < ASKED + 1 {
        return Err(ARITY);
    }
    let now = number(args[0])? as u64;
    let most = number(args[1])? as usize;
    let purpose = if args[2] == b"required" {
        LeafPurpose::Required
    } else if args[2] == b"if-present" {
        LeafPurpose::IfPresent
    } else {
        return Err(Stop::Protocol("unknown purpose"));
    };
    let wildcards = if args[3] == b"wildcards" {
        true
    } else if args[3] == b"no-wildcards" {
        false
    } else {
        return Err(Stop::Protocol("unknown rule for wildcards"));
    };
    let listed = items(args[4])?;
    let mut suffixes: Vec<&[u8]> = Vec::new();
    for i in 0..listed.len() {
        suffixes.push(&listed[i]);
    }
    let Some(suffixes) = x509::suffix_rules(&suffixes) else {
        return Err(Stop::Refused("BadSuffixRules"));
    };
    let max_lifetime = if args[5] == b"-" { None } else { Some(number(args[5])? as u64) };
    let (work, signatures) = (number(args[6])?, number(args[7])?);
    let policy = Policy { purpose, wildcards, suffixes, max_lifetime, most, work, signatures };
    let name = bytes(args[9])?;
    let server = if args[8] == b"dns" {
        ServerName::Host { name: &name }
    } else if args[8] == b"ip" {
        ServerName::Address { bytes: &name }
    } else {
        return Err(Stop::Protocol("unknown server kind"));
    };
    let count = number(args[10])? as usize;
    if count > args.len() - ASKED - 1 {
        return Err(ARITY);
    }
    let mut ders = Vec::new();
    for i in ASKED..args.len() {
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
        match x509::parse_anchor(&ders[i]) {
            Ok(anchor) => anchors.push(anchor),
            Err(error) => unread = Some(error),
        }
    }
    match x509::validate_chain(&leaf, &intermediates, &anchors, now, server, policy) {
        Ok(()) => Ok(b"ok".to_vec()),
        Err(ChainError::UntrustedRoot) => match unread {
            Some(error) => Err(Stop::RefusedAt("anchor", error_name(error))),
            None => Err(Stop::Refused(chain_name(ChainError::UntrustedRoot))),
        },
        Err(error) => Err(Stop::Refused(chain_name(error))),
    }
}
