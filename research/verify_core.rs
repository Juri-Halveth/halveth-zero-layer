//! Link this identical timing harness to either prebuilt, trusted release library.
use halveth_zero_layer::{
    ML_SIGNATURE_BYTES, SLH_SIGNATURE_BYTES, UPDATE_BODY_BYTES, verify_update,
};
use ml_dsa::{EncodedVerifyingKey, MlDsa87, VerifyingKey};
use slh_dsa::Sha2_256s;
use std::hint::black_box;
use std::io::{self, Read};
use std::time::Instant;

fn main() -> Result<(), Box<dyn std::error::Error>> {
    const TOTAL: usize = 2592 + 64 + UPDATE_BODY_BYTES + ML_SIGNATURE_BYTES + SLH_SIGNATURE_BYTES;
    let mut input = [0; TOTAL];
    let mut reader = io::stdin().lock();
    reader.read_exact(&mut input)?;
    if reader.read(&mut [0])? != 0 {
        return Err("trailing bytes".into());
    }
    let (a, rest) = input.split_at(2592);
    let (b, rest) = rest.split_at(64);
    let (body, proof) = rest.split_at(UPDATE_BODY_BYTES);
    let ml = VerifyingKey::decode(&EncodedVerifyingKey::<MlDsa87>::try_from(a)?);
    let slh = slh_dsa::VerifyingKey::<Sha2_256s>::try_from(b).map_err(|_| "SLH key")?;
    let body: &[u8; UPDATE_BODY_BYTES] = body.try_into()?;
    let check = || {
        verify_update(
            black_box(body),
            black_box(&ml),
            black_box(&slh),
            black_box(proof),
        )
        .map_err(|_| "verification failed")
    };
    for _ in 0..8 {
        check()?;
    }
    let start = Instant::now();
    for _ in 0..128 {
        check()?;
    }
    println!("{}", start.elapsed().as_nanos());
    Ok(())
}
