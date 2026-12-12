use halveth_zero_layer::{FLOOR_BODY_BYTES, ML_SIGNATURE_BYTES, SLH_SIGNATURE_BYTES, verify_floor};
use ml_dsa::{EncodedVerifyingKey, MlDsa87, VerifyingKey};
use slh_dsa::Sha2_256s;
use std::io::{self, Read};

fn main() -> Result<(), Box<dyn std::error::Error>> {
    const ML_KEY: usize = 2592;
    const SLH_KEY: usize = 64;
    const TOTAL: usize =
        ML_KEY + SLH_KEY + FLOOR_BODY_BYTES + ML_SIGNATURE_BYTES + SLH_SIGNATURE_BYTES;
    let mut data = Vec::new();
    io::stdin()
        .take((TOTAL + 1) as u64)
        .read_to_end(&mut data)?;
    if data.len() != TOTAL {
        return Err("invalid length".into());
    }
    let (ml, rest) = data.split_at(ML_KEY);
    let (slh, rest) = rest.split_at(SLH_KEY);
    let (body, signatures) = rest.split_at(FLOOR_BODY_BYTES);
    let ml = VerifyingKey::decode(&EncodedVerifyingKey::<MlDsa87>::try_from(ml)?);
    let slh = slh_dsa::VerifyingKey::<Sha2_256s>::try_from(slh).map_err(|_| "invalid SLH key")?;
    verify_floor(body.try_into()?, &ml, &slh, signatures)
        .map_err(|_| "minimum-version decision rejected".into())
}
