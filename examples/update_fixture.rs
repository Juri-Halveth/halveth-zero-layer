//! Public fixture keys only. Writes a fixture to stdout, never a private key.
use halveth_zero_layer::{UPDATE_BODY_BYTES, update_message};
use ml_dsa::{Keypair, MlDsa87, Signer};
use slh_dsa::Sha2_256s;
use std::io::{self, Read, Write};

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let mut args = std::env::args().skip(1);
    let (alternate_ml, alternate_slh) = match args.next().as_deref() {
        None => (false, false),
        Some("other-ml") => (true, false),
        Some("other-slh") => (false, true),
        Some(_) => return Err("unknown fixture".into()),
    };
    if args.next().is_some() {
        return Err("expected at most one fixture name".into());
    }
    let mut input = io::stdin().lock();
    let mut body = [0; UPDATE_BODY_BYTES];
    input.read_exact(&mut body)?;
    if input.read(&mut [0])? != 0 {
        return Err("trailing manifest bytes".into());
    }
    let ml =
        ml_dsa::SigningKey::<MlDsa87>::from_seed(&[if alternate_ml { 21 } else { 1 }; 32].into());
    let slh = slh_dsa::SigningKey::<Sha2_256s>::slh_keygen_internal(
        &[if alternate_slh { 22 } else { 2 }; 32],
        &[3; 32],
        &[4; 32],
    );
    let message = update_message(&body);
    let first: ml_dsa::Signature<MlDsa87> = ml.sign(&message);
    let second: slh_dsa::Signature<Sha2_256s> = slh.sign(&message);
    let mut out = io::stdout().lock();
    out.write_all(&ml.verifying_key().encode())?;
    out.write_all(&slh.verifying_key().to_bytes())?;
    out.write_all(&first.encode())?;
    out.write_all(&second.to_bytes())?;
    Ok(())
}
