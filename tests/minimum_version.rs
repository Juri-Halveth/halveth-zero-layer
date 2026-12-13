use halveth_zero_layer::{
    floor_message, revoke_message, update_message, verify_floor, verify_update,
};
use ml_dsa::{Keypair, MlDsa87, Signer};
use slh_dsa::Sha2_256s;

#[test]
fn floor_has_distinct_domain_and_requires_both_real_signatures() {
    let body: [u8; 220] = std::array::from_fn(|i| i as u8);
    let floor = floor_message(&body);
    assert!(floor.starts_with(b"HALVETH/min-version/quantus-node/v2/"));
    assert_eq!(&floor[floor.len() - body.len()..], &body);
    assert_ne!(floor.as_slice(), update_message(&body).as_slice());
    assert_ne!(floor.as_slice(), revoke_message(&body).as_slice());
    let ml = ml_dsa::SigningKey::<MlDsa87>::from_seed(&[1; 32].into());
    let slh = slh_dsa::SigningKey::<Sha2_256s>::slh_keygen_internal(&[2; 32], &[3; 32], &[4; 32]);
    let first: ml_dsa::Signature<MlDsa87> = ml.sign(&floor);
    let second: slh_dsa::Signature<Sha2_256s> = slh.sign(&floor);
    let mut proof = [first.encode().as_slice(), second.to_bytes().as_slice()].concat();
    assert!(verify_floor(&body, &ml.verifying_key(), slh.as_ref(), &proof).is_ok());
    assert!(verify_update(&body, &ml.verifying_key(), slh.as_ref(), &proof).is_err());
    for offset in [0, 4627] {
        proof[offset] ^= 1;
        assert!(verify_floor(&body, &ml.verifying_key(), slh.as_ref(), &proof).is_err());
        proof[offset] ^= 1;
    }
    let mut changed = body;
    changed[7] ^= 1;
    assert!(verify_floor(&changed, &ml.verifying_key(), slh.as_ref(), &proof).is_err());
}
