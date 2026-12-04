use halveth_zero_layer::{BuildApproval, ML_SIGNATURE_BYTES, SLH_SIGNATURE_BYTES, verify_approval};
use ml_dsa::{Keypair, MlDsa87, Signer};
use slh_dsa::Sha2_256s;
use std::time::Instant;

#[test]
fn two_signatures_for_one_build() {
    // Public, reproducible test inputs. These keys have no authority anywhere.
    let ml = ml_dsa::SigningKey::<MlDsa87>::from_seed(&[1; 32].into());
    let slh = slh_dsa::SigningKey::<Sha2_256s>::slh_keygen_internal(&[2; 32], &[3; 32], &[4; 32]);
    let approval = BuildApproval {
        network: [5; 32],
        policy: [6; 32],
        request: [7; 16],
        artifact_sha256: [8; 32],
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
            artifact_sha256: [9; 32],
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
        "Accepted original; rejected both single signatures, four changed fields, separate signature damage and trailing bytes."
    );
}
