#![no_std]

use ml_dsa::{MlDsa87, Verifier};
use slh_dsa::Sha2_256s;

const DOMAIN: &[u8] = b"HALVETH/approve-build/v2/ML-DSA-87+SLH-DSA-SHA2-256s/SHA-512+SHA3-512\0";
pub const ML_SIGNATURE_BYTES: usize = 4_627;
pub const SLH_SIGNATURE_BYTES: usize = 29_792;

/// All fields have fixed widths. The caller supplies the expected network and policy.
#[derive(Clone, Copy)]
pub struct BuildApproval {
    pub network: [u8; 32],
    pub policy: [u8; 32],
    pub request: [u8; 16],
    pub artifact_sha512: [u8; 64],
    pub artifact_sha3_512: [u8; 64],
}

impl BuildApproval {
    pub fn signing_bytes(&self) -> [u8; DOMAIN.len() + 208] {
        let mut bytes = [0; DOMAIN.len() + 208];
        let mut cursor = bytes.as_mut_slice();
        for field in [
            DOMAIN,
            &self.network,
            &self.policy,
            &self.request,
            &self.artifact_sha512,
            &self.artifact_sha3_512,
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
    verify_pair(&approval.signing_bytes(), ml_key, slh_key, signatures)
}

/// Wire body: target[32], policy[32], request[16], three u32 BE versions, SHA-512[64], SHA3-512[64].
pub const UPDATE_BODY_BYTES: usize = 220;
const UPDATE_DOMAIN: &[u8] =
    b"HALVETH/install/quantus-node/v2/ML-DSA-87+SLH-DSA-SHA2-256s/SHA-512+SHA3-512\0";
const REVOKE_DOMAIN: &[u8] =
    b"HALVETH/revoke/quantus-node/v2/ML-DSA-87+SLH-DSA-SHA2-256s/SHA-512+SHA3-512\0";
const FLOOR_DOMAIN: &[u8] =
    b"HALVETH/min-version/quantus-node/v2/ML-DSA-87+SLH-DSA-SHA2-256s/SHA-512+SHA3-512\0";
/// Magic[8], genesis[32], group[32], target[32], policy[32], sequence[u64 BE],
/// minimum version[3 x u32 BE], previous certificate SHA-512[64].
pub const FLOOR_BODY_BYTES: usize = 220;

pub fn update_message(
    body: &[u8; UPDATE_BODY_BYTES],
) -> [u8; UPDATE_DOMAIN.len() + UPDATE_BODY_BYTES] {
    let mut message = [0; UPDATE_DOMAIN.len() + UPDATE_BODY_BYTES];
    message[..UPDATE_DOMAIN.len()].copy_from_slice(UPDATE_DOMAIN);
    message[UPDATE_DOMAIN.len()..].copy_from_slice(body);
    message
}

pub fn verify_update(
    body: &[u8; UPDATE_BODY_BYTES],
    ml_key: &ml_dsa::VerifyingKey<MlDsa87>,
    slh_key: &slh_dsa::VerifyingKey<Sha2_256s>,
    signatures: &[u8],
) -> Result<(), ml_dsa::Error> {
    verify_pair(&update_message(body), ml_key, slh_key, signatures)
}

/// A terminal cancellation of this exact update body. The separate domain
/// prevents an update signature from serving as a revocation signature.
pub fn revoke_message(
    body: &[u8; UPDATE_BODY_BYTES],
) -> [u8; REVOKE_DOMAIN.len() + UPDATE_BODY_BYTES] {
    let mut message = [0; REVOKE_DOMAIN.len() + UPDATE_BODY_BYTES];
    message[..REVOKE_DOMAIN.len()].copy_from_slice(REVOKE_DOMAIN);
    message[REVOKE_DOMAIN.len()..].copy_from_slice(body);
    message
}

pub fn verify_revocation(
    body: &[u8; UPDATE_BODY_BYTES],
    ml_key: &ml_dsa::VerifyingKey<MlDsa87>,
    slh_key: &slh_dsa::VerifyingKey<Sha2_256s>,
    signatures: &[u8],
) -> Result<(), ml_dsa::Error> {
    verify_pair(&revoke_message(body), ml_key, slh_key, signatures)
}

/// Domain-separated minimum-version decision. The chain only orders and publishes
/// this decision; HALVETH's two policy keys remain its release authority.
pub fn floor_message(body: &[u8; FLOOR_BODY_BYTES]) -> [u8; FLOOR_DOMAIN.len() + FLOOR_BODY_BYTES] {
    let mut message = [0; FLOOR_DOMAIN.len() + FLOOR_BODY_BYTES];
    message[..FLOOR_DOMAIN.len()].copy_from_slice(FLOOR_DOMAIN);
    message[FLOOR_DOMAIN.len()..].copy_from_slice(body);
    message
}

pub fn verify_floor(
    body: &[u8; FLOOR_BODY_BYTES],
    ml_key: &ml_dsa::VerifyingKey<MlDsa87>,
    slh_key: &slh_dsa::VerifyingKey<Sha2_256s>,
    signatures: &[u8],
) -> Result<(), ml_dsa::Error> {
    verify_pair(&floor_message(body), ml_key, slh_key, signatures)
}

fn verify_pair(
    message: &[u8],
    ml_key: &ml_dsa::VerifyingKey<MlDsa87>,
    slh_key: &slh_dsa::VerifyingKey<Sha2_256s>,
    signatures: &[u8],
) -> Result<(), ml_dsa::Error> {
    if signatures.len() != ML_SIGNATURE_BYTES + SLH_SIGNATURE_BYTES {
        return Err(ml_dsa::Error::new());
    }
    let (ml, slh) = signatures.split_at(ML_SIGNATURE_BYTES);
    ml_key.verify(message, &ml_dsa::Signature::try_from(ml)?)?;
    slh_key.verify(message, &slh_dsa::Signature::try_from(slh)?)
}
