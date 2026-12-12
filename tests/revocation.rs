use halveth_zero_layer::{revoke_message, update_message, verify_revocation, verify_update};
use ml_dsa::{Keypair, MlDsa87, Signer};
use slh_dsa::Sha2_256s;

#[test]
fn exact_revocation_domain_and_real_signature_separation() {
    let body: [u8; 220] = std::array::from_fn(|i| i as u8);
    let prefix = b"HALVETH/revoke/quantus-node/v2/ML-DSA-87+SLH-DSA-SHA2-256s/SHA-512+SHA3-512\0";
    let message = revoke_message(&body);
    assert_eq!(&message[..prefix.len()], prefix);
    assert_eq!(&message[prefix.len()..], &body);
    assert_ne!(message.as_slice(), update_message(&body).as_slice());

    let ml = ml_dsa::SigningKey::<MlDsa87>::from_seed(&[1; 32].into());
    let slh = slh_dsa::SigningKey::<Sha2_256s>::slh_keygen_internal(&[2; 32], &[3; 32], &[4; 32]);
    let sign = |input: &[u8]| {
        let a: ml_dsa::Signature<MlDsa87> = ml.sign(input);
        let b: slh_dsa::Signature<Sha2_256s> = slh.sign(input);
        [a.encode().as_slice(), b.to_bytes().as_slice()].concat()
    };
    let revoked = sign(&message);
    let updated = sign(&update_message(&body));
    let key = ml.verifying_key();
    assert!(verify_revocation(&body, &key, slh.as_ref(), &revoked).is_ok());
    assert!(verify_update(&body, &key, slh.as_ref(), &updated).is_ok());
    assert!(verify_update(&body, &key, slh.as_ref(), &revoked).is_err());
    assert!(verify_revocation(&body, &key, slh.as_ref(), &updated).is_err());
    for offset in [0, 32, 64, 92, 156, 219] {
        let mut changed = body;
        changed[offset] ^= 1;
        assert!(verify_revocation(&changed, &key, slh.as_ref(), &revoked).is_err());
    }
}
