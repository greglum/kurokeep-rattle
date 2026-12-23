//! `pgclient::BatchBuilder` with texts for the names and the errors.

use pgclient::{Batch, BatchBuilder};
use pgwire::{EncodeError, Format, Target};

pub struct Draft {
    builder: BatchBuilder,
}

fn written(message: Result<(), EncodeError>) -> Result<(), String> {
    message.map_err(|why| {
        String::from(match why {
            EncodeError::NulInString => "not written: a zero byte",
            EncodeError::TooMany => "not written: too many",
            EncodeError::FormatCount => "not written: the count of formats",
            EncodeError::TooLong => "not written: too long",
        })
    })
}

impl Draft {
    pub fn new() -> Draft {
        Draft { builder: BatchBuilder::new() }
    }

    pub fn parse(&mut self, name: &str, text: &str, types: &[u32]) -> Result<(), String> {
        written(self.builder.parse(name.as_bytes(), text.as_bytes(), types))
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
        written(self.builder.bind(portal.as_bytes(), statement.as_bytes(), formats, params, results))
    }

    pub fn describe_statement(&mut self, name: &str) -> Result<(), String> {
        written(self.builder.describe_statement(name.as_bytes()))
    }

    pub fn describe_portal(&mut self, name: &str) -> Result<(), String> {
        written(self.builder.describe_portal(name.as_bytes()))
    }

    pub fn execute(&mut self, portal: &str, rows: u32) -> Result<(), String> {
        written(self.builder.execute(portal.as_bytes(), rows))
    }

    pub fn close(&mut self, target: Target, name: &str) -> Result<(), String> {
        written(self.builder.close(target, name.as_bytes()))
    }

    pub fn flush(&mut self) {
        self.builder.flush();
    }

    pub fn sync(self) -> Batch {
        self.builder.sync()
    }
}

/// Parse, Bind, describe the portal, Execute and Sync, with values in the text format.
pub fn whole(text: &str, types: &[u32], params: &[Option<&[u8]>]) -> Result<Batch, String> {
    let mut draft = Draft::new();
    draft.parse("", text, types)?;
    draft.bind("", "", params)?;
    draft.describe_portal("")?;
    draft.execute("", 0)?;
    Ok(draft.sync())
}
