use halveth_zero_layer::{
    BuildApproval, ML_SIGNATURE_BYTES, SLH_SIGNATURE_BYTES, update_message, verify_approval,
    verify_update,
};
use ml_dsa::{Keypair, MlDsa87, Signer};
use slh_dsa::Sha2_256s;
use std::time::Instant;

#[test]
fn v2_messages_match_the_wire_format() {
    let job = BuildApproval {
        network: [1; 32],
        policy: [2; 32],
        request: [3; 16],
        artifact_sha512: [4; 64],
        artifact_sha3_512: [5; 64],
    };
    let mut build =
        b"HALVETH/approve-build/v2/ML-DSA-87+SLH-DSA-SHA2-256s/SHA-512+SHA3-512\0".to_vec();
    build.extend([1; 32]);
    build.extend([2; 32]);
    build.extend([3; 16]);
    build.extend([4; 64]);
    build.extend([5; 64]);
    assert_eq!(job.signing_bytes().as_slice(), build);

    let body = std::array::from_fn(|i| i as u8);
    let mut update =
        b"HALVETH/install/quantus-node/v2/ML-DSA-87+SLH-DSA-SHA2-256s/SHA-512+SHA3-512\0".to_vec();
    update.extend(0u8..220);
    assert_eq!(update_message(&body).as_slice(), update);
}

#[test]
fn two_signatures_for_one_build() {
    // Public, reproducible test inputs. These keys have no authority anywhere.
    let ml = ml_dsa::SigningKey::<MlDsa87>::from_seed(&[1; 32].into());
    let slh = slh_dsa::SigningKey::<Sha2_256s>::slh_keygen_internal(&[2; 32], &[3; 32], &[4; 32]);
    let approval = BuildApproval {
        network: [5; 32],
        policy: [6; 32],
        request: [7; 16],
        artifact_sha512: [8; 64],
        artifact_sha3_512: [10; 64],
    };
    let message = approval.signing_bytes();
    let start = Instant::now();
    let first: ml_dsa::Signature<MlDsa87> = ml.sign(&message);
    let ml_time = start.elapsed();
    let start = Instant::now();
    let second: slh_dsa::Signature<Sha2_256s> = slh.sign(&message);
    let slh_time = start.elapsed();
    let (first, second) = (first.encode(), second.to_bytes());
    assert_eq!(
        (first.len(), second.len()),
        (ML_SIGNATURE_BYTES, SLH_SIGNATURE_BYTES)
    );
    let mut both = [first.as_slice(), second.as_slice()].concat();
    let ml_pub = ml.verifying_key();
    let check = |job: &BuildApproval, proof: &[u8]| {
        verify_approval(job, &ml_pub, slh.as_ref(), proof).is_ok()
    };

    let start = Instant::now();
    assert!(check(&approval, &both));
    let verify_time = start.elapsed();
    assert!(!check(&approval, &first));
    assert!(!check(&approval, &second));
    for changed in [
        BuildApproval {
            artifact_sha512: [9; 64],
            ..approval
        },
        BuildApproval {
            artifact_sha3_512: [9; 64],
            ..approval
        },
        BuildApproval {
            network: [9; 32],
            ..approval
        },
        BuildApproval {
            policy: [9; 32],
            ..approval
        },
        BuildApproval {
            request: [9; 16],
            ..approval
        },
    ] {
        assert!(!check(&changed, &both));
    }
    for offset in [0, ML_SIGNATURE_BYTES] {
        both[offset] ^= 1;
        assert!(!check(&approval, &both));
        both[offset] ^= 1;
    }
    both.push(0);
    assert!(!check(&approval, &both));
    println!(
        "Signature bytes: {} + {} = {}",
        first.len(),
        second.len(),
        first.len() + second.len()
    );
    println!(
        "Single host sample: ML sign {ml_time:?}, SLH sign {slh_time:?}, dual verify {verify_time:?}"
    );
    println!(
        "Accepted original; rejected both single signatures, five changed fields, separate signature damage and trailing bytes."
    );
}

#[test]
fn both_signatures_require_the_exact_update_domain() {
    let ml = ml_dsa::SigningKey::<MlDsa87>::from_seed(&[1; 32].into());
    let slh = slh_dsa::SigningKey::<Sha2_256s>::slh_keygen_internal(&[2; 32], &[3; 32], &[4; 32]);
    let body = std::array::from_fn(|i| i as u8);
    let sign = |msg: &[u8]| {
        let a: ml_dsa::Signature<MlDsa87> = ml.sign(msg);
        let b: slh_dsa::Signature<Sha2_256s> = slh.sign(msg);
        [a.encode().as_slice(), b.to_bytes().as_slice()].concat()
    };
    let key = ml.verifying_key();
    let accept = |proof: &[u8]| verify_update(&body, &key, slh.as_ref(), proof).is_ok();
    let good = sign(&update_message(&body));
    assert!(accept(&good));
    // Keep every body byte unchanged. Vary only the signed domain.
    for prefix in [
        b"HALVETH/install/quantus-node/v1/ML-DSA-87+SLH-DSA-SHA2-256s\0".as_slice(),
        b"HALVETH/install/quantus-node/v1/ML-DSA-87+SLH-DSA-SHA2-256s/SHA-512+SHA3-512\0",
        b"HALVETH/approve-build/v2/ML-DSA-87+SLH-DSA-SHA2-256s/SHA-512+SHA3-512\0",
        b"HALVETH/install/quantus-node/v2/ML-DSA-87+SLH-DSA-SHA2-256s/SHA3-512+SHA-512\0",
    ] {
        let other = sign(&[prefix, &body].concat());
        assert!(!accept(&other));
        for (a, b) in [(&good, &other), (&other, &good)] {
            let mixed = [&a[..ML_SIGNATURE_BYTES], &b[ML_SIGNATURE_BYTES..]].concat();
            assert!(!accept(&mixed));
        }
    }
}
