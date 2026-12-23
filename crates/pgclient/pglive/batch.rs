//! The messages of one extended query, and the list of requests that the state machine of `pgwire` takes.

use pgwire::{EncodeError, Format, Request, Target};

pub struct Batch {
    pub bytes: Vec<u8>,
    pub requests: Vec<Request>,
}

fn written(message: Result<Vec<u8>, EncodeError>) -> Result<Vec<u8>, String> {
    message.map_err(|why| {
        String::from(match why {
            EncodeError::NulInString => "not written: a zero byte",
            EncodeError::TooMany => "not written: too many",
            EncodeError::FormatCount => "not written: the count of formats",
            EncodeError::TooLong => "not written: too long",
        })
    })
}

impl Batch {
    pub fn new() -> Batch {
        Batch { bytes: Vec::new(), requests: Vec::new() }
    }

    fn add(&mut self, request: Request, message: Result<Vec<u8>, EncodeError>) -> Result<(), String> {
        self.bytes.extend_from_slice(&written(message)?);
        self.requests.push(request);
        Ok(())
    }

    pub fn parse(&mut self, name: &str, text: &str, types: &[u32]) -> Result<(), String> {
        self.add(Request::Parse, pgwire::parse(name.as_bytes(), text.as_bytes(), types))
    }

    pub fn bind(&mut self, portal: &str, statement: &str, params: &[Option<&[u8]>]) -> Result<(), String> {
        self.bind_as(portal, statement, &[], params, &[])
    }

    pub fn bind_as(
        &mut self,
        portal: &str,
        statement: &str,
        formats: &[Format],
        params: &[Option<&[u8]>],
        results: &[Format],
    ) -> Result<(), String> {
        let message = pgwire::bind(portal.as_bytes(), statement.as_bytes(), formats, params, results);
        self.add(Request::Bind, message)
    }

    pub fn describe_statement(&mut self, name: &str) -> Result<(), String> {
        self.add(Request::DescribeStatement, pgwire::describe(Target::Statement, name.as_bytes()))
    }

    pub fn describe_portal(&mut self, name: &str) -> Result<(), String> {
        self.add(Request::DescribePortal, pgwire::describe(Target::Portal, name.as_bytes()))
    }

    pub fn execute(&mut self, portal: &str, rows: u32) -> Result<(), String> {
        self.add(Request::Execute, pgwire::execute(portal.as_bytes(), rows))
    }

    pub fn close(&mut self, target: Target, name: &str) -> Result<(), String> {
        self.add(Request::Close, pgwire::close(target, name.as_bytes()))
    }

    /// A Flush has no answer, so it is no request.
    pub fn flush(&mut self) {
        self.bytes.extend_from_slice(&pgwire::FLUSH);
    }

    pub fn sync(&mut self) {
        self.bytes.extend_from_slice(&pgwire::SYNC);
        self.requests.push(Request::Sync);
    }
}

/// Parse, Bind, describe the portal, Execute and Sync, with values in the text format.
pub fn whole(text: &str, types: &[u32], params: &[Option<&[u8]>]) -> Result<Batch, String> {
    let mut batch = Batch::new();
    batch.parse("", text, types)?;
    batch.bind("", "", params)?;
    batch.describe_portal("")?;
    batch.execute("", 0)?;
    batch.sync();
    Ok(batch)
}
