use ed25519_dalek::SigningKey;
use ultron_core::signing::{
    derive_signing_key, sign, verify, SignatureError, DENIAL_PROOF_BAD_SIGNATURE,
};
use zeroize::Zeroizing;

const INTENT_BYTES: &[u8] = &[0x0a, 0x08, b'e', b'c', b'h', b'o', b'.', b's', b'a', b'y'];
const EFFECT_BYTES: &[u8] = &[0x18, 0x01, 0x22, 0x02, b'T', b'0'];
const NONCE: [u8; 16] = [
    0x00, 0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x08, 0x09, 0x0a, 0x0b, 0x0c, 0x0d, 0x0e,
    0x0f,
];
const TIMESTAMP_NS: i64 = 123_456_789;

fn test_key(seed_bytes: [u8; 32]) -> SigningKey {
    let mut seed = Zeroizing::new(seed_bytes);
    let key = derive_signing_key(&mut seed);
    assert!(seed.iter().all(|byte| *byte == 0));
    key
}

#[test]
fn ed25519_round_trip_and_mutations_are_rejected() {
    let signing_key = test_key([0x42; 32]);
    let signed = sign(
        &signing_key,
        INTENT_BYTES,
        EFFECT_BYTES,
        &NONCE,
        TIMESTAMP_NS,
    )
    .expect("sign canonical input");
    assert_eq!(
        verify(
            &signed.issuer_public_key,
            &signed.signature,
            INTENT_BYTES,
            EFFECT_BYTES,
            &NONCE,
            TIMESTAMP_NS
        ),
        Ok(())
    );

    let wrong_key = test_key([0x24; 32]);
    let assert_bad_signature = |public_key: &[u8; 32],
                                intent: &[u8],
                                effect: &[u8],
                                nonce: &[u8],
                                timestamp_ns: i64| {
        let error = verify(
            public_key,
            &signed.signature,
            intent,
            effect,
            nonce,
            timestamp_ns,
        )
        .expect_err("mutated signed input must be rejected");
        assert_eq!(error, SignatureError::BadSignature);
        assert_eq!(error.to_string(), DENIAL_PROOF_BAD_SIGNATURE);
    };
    assert_bad_signature(
        &wrong_key.verifying_key().to_bytes(),
        INTENT_BYTES,
        EFFECT_BYTES,
        &NONCE,
        TIMESTAMP_NS,
    );

    let mut changed_nonce = NONCE;
    changed_nonce[0] ^= 1;
    assert_bad_signature(
        &signed.issuer_public_key,
        INTENT_BYTES,
        EFFECT_BYTES,
        &changed_nonce,
        TIMESTAMP_NS,
    );

    assert_bad_signature(
        &signed.issuer_public_key,
        INTENT_BYTES,
        EFFECT_BYTES,
        &NONCE,
        TIMESTAMP_NS ^ 1,
    );

    let mut changed_intent = INTENT_BYTES.to_vec();
    changed_intent[0] ^= 1;
    assert_bad_signature(
        &signed.issuer_public_key,
        &changed_intent,
        EFFECT_BYTES,
        &NONCE,
        TIMESTAMP_NS,
    );
}

#[test]
fn ed25519_known_answer_signature() {
    let signing_key = test_key(std::array::from_fn(|index| index as u8));
    let signed = sign(
        &signing_key,
        INTENT_BYTES,
        EFFECT_BYTES,
        &NONCE,
        TIMESTAMP_NS,
    )
    .expect("sign fixed input");
    let signature_hex = signed
        .signature
        .iter()
        .map(|byte| format!("{byte:02x}"))
        .collect::<String>();
    assert_eq!(
        signature_hex,
        "f4c00f9ad0b7ce880002bca6c4f17a89b2c45cb1db816d648b69b8f801654c9a2eeab6a03c79873aa091b6efbd5d2b4bbb5ef7461e7ed1bdddab53906cb61b0c"
    );
}
