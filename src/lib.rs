#![no_std]

use ml_dsa::{MlDsa87, Verifier};
use slh_dsa::Sha2_256s;

const DOMAIN: &[u8] = b"HALVETH/approve-build/v1/ML-DSA-87+SLH-DSA-SHA2-256s\0";
pub const ML_SIGNATURE_BYTES: usize = 4_627;
pub const SLH_SIGNATURE_BYTES: usize = 29_792;

/// All fields have fixed widths. The caller supplies the expected network and policy.
#[derive(Clone, Copy)]
pub struct BuildApproval {
    pub network: [u8; 32],
    pub policy: [u8; 32],
    pub request: [u8; 16],
    pub artifact_sha256: [u8; 32],
}

impl BuildApproval {
    pub fn signing_bytes(&self) -> [u8; DOMAIN.len() + 112] {
        let mut bytes = [0; DOMAIN.len() + 112];
        let mut cursor = bytes.as_mut_slice();
        for field in [
            DOMAIN,
            &self.network,
            &self.policy,
            &self.request,
            &self.artifact_sha256,
        ] {
            let (slot, rest) = cursor.split_at_mut(field.len());
            slot.copy_from_slice(field);
            cursor = rest;
        }
        bytes
    }
}

/// Supply the two public keys from the trusted policy, independently of the submitted signatures.
/// A successful check alone cannot enforce expiry, one-time use, or execution of the build.
pub fn verify_approval(
    approval: &BuildApproval,
    ml_key: &ml_dsa::VerifyingKey<MlDsa87>,
    slh_key: &slh_dsa::VerifyingKey<Sha2_256s>,
    signatures: &[u8],
) -> Result<(), ml_dsa::Error> {
    if signatures.len() != ML_SIGNATURE_BYTES + SLH_SIGNATURE_BYTES {
        return Err(ml_dsa::Error::new());
    }
    let (ml, slh) = signatures.split_at(ML_SIGNATURE_BYTES);
    let message = approval.signing_bytes();
    ml_key.verify(&message, &ml_dsa::Signature::try_from(ml)?)?;
    slh_key.verify(&message, &slh_dsa::Signature::try_from(slh)?)
}
