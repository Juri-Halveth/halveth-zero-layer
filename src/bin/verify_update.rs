use halveth_zero_layer::{
    ML_SIGNATURE_BYTES, SLH_SIGNATURE_BYTES, UPDATE_BODY_BYTES, verify_update,
};
use ml_dsa::{EncodedVerifyingKey, MlDsa87, VerifyingKey};
use slh_dsa::Sha2_256s;
use std::io::{self, Read};

fn main() -> Result<(), Box<dyn std::error::Error>> {
    const ML_KEY: usize = 2592;
    const SLH_KEY: usize = 64;
    const TOTAL: usize =
        ML_KEY + SLH_KEY + UPDATE_BODY_BYTES + ML_SIGNATURE_BYTES + SLH_SIGNATURE_BYTES;
    let mut data = Vec::new();
    io::stdin()
        .take((TOTAL + 1) as u64)
        .read_to_end(&mut data)?;
    if data.len() != TOTAL {
        return Err("invalid length".into());
    }
    let (ml, rest) = data.split_at(ML_KEY);
    let (slh, rest) = rest.split_at(SLH_KEY);
    let (body, signatures) = rest.split_at(UPDATE_BODY_BYTES);
    let encoded = EncodedVerifyingKey::<MlDsa87>::try_from(ml)?;
    let ml = VerifyingKey::decode(&encoded);
    let slh = slh_dsa::VerifyingKey::<Sha2_256s>::try_from(slh).map_err(|_| "invalid SLH key")?;
    verify_update(body.try_into()?, &ml, &slh, signatures).map_err(|_| "approval rejected".into())
}
