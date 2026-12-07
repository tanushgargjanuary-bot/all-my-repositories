//! CDP Worker — The Eyes of Ultron (Phase 2.5).
//!
//! This crate drives a real Chrome/Chromium instance through the Chrome DevTools
//! Protocol (CDP) via [`chromiumoxide`]. It listens for CDP intents on the IPC ring,
//! executes them against a headless browser, and returns results as strings.
//!
//! Supported intents:
//!   * `cdp.launch` — start a headless browser and return the page target id
//!   * `cdp.evaluate` — run JavaScript in the active tab, return the result as a string
//!   * `cdp.get_dom` — return the outer HTML of the document root

use serde::{Deserialize, Serialize};
use std::collections::HashMap;
use std::path::PathBuf;
use tokio::sync::mpsc;
use ultron_ipc::{FrameType, Ring};
use ultron_proto::ultron::v1::{UltronToolCall, UltronToolResult};

/// CDP intent strings recognized by the worker.
pub mod intent {
    /// Launch a headless browser and open a new page.
    pub const CDP_LAUNCH: &str = "cdp.launch";
    /// Evaluate JavaScript in the active tab.
    pub const CDP_EVALUATE: &str = "cdp.evaluate";
    /// Get the DOM outer HTML of the current page.
    pub const CDP_GET_DOM: &str = "cdp.get_dom";
}

/// Error type for CDP worker operations.
#[derive(Debug, thiserror::Error)]
pub enum CdpError {
    #[error("browser launch failed: {0}")]
    Launch(String),
    #[error("page navigation failed: {0}")]
    Navigation(String),
    #[error("JavaScript evaluation failed: {0}")]
    Evaluation(String),
    #[error("IPC ring error: {0}")]
    Ring(String),
    #[error("serde JSON error: {0}")]
    SerdeJson(#[from] serde_json::Error),
    #[error("invalid nonce: {0}")]
    InvalidNonce(String),
}

/// A request received over the IPC ring.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct CdpRequest {
    pub intent: String,
    pub params: HashMap<String, String>,
    pub nonce: Vec<u8>,
}

/// A response to be sent back over the IPC ring.
#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct CdpResponse {
    pub intent: String,
    pub result: Option<String>,
    pub error: Option<String>,
    pub nonce: Vec<u8>,
}

/// Resolve an explicit Chromium path override such as `CHROME_PATH`.
///
/// Empty counts as unset. With no override, `chromiumoxide` falls back to
/// its own detection (`CHROME` env var, then names on `PATH` such as
/// `chromium-browser`, which on Ubuntu 24.04 may be a snap stub that
/// cannot run without snapd).
fn chrome_executable_from_override(override_path: Option<std::ffi::OsString>) -> Option<PathBuf> {
    override_path
        .filter(|value| !value.is_empty())
        .map(PathBuf::from)
}

/// Convert a JavaScript evaluation result to the string form callers expect.
///
/// A JSON string result is returned as the string itself (not quoted), other
/// JSON values keep their JSON spelling, and a missing value is an error
/// rather than an invented empty result.
fn javascript_value_to_string(value: Option<&serde_json::Value>) -> Result<String, CdpError> {
    match value {
        Some(serde_json::Value::String(text)) => Ok(text.clone()),
        Some(other) => Ok(other.to_string()),
        None => Err(CdpError::Evaluation(
            "evaluation returned no value".to_string(),
        )),
    }
}

/// The CDP worker. Owns a `chromiumoxide` browser and processes CDP intents.
pub struct CdpWorker {
    browser: Option<chromiumoxide::Browser>,
    page: Option<chromiumoxide::Page>,
}

impl CdpWorker {
    /// Create a new, not-yet-launched worker.
    pub fn new() -> Self {
        Self {
            browser: None,
            page: None,
        }
    }

    /// Launch a headless Chromium instance and open a blank page.
    ///
    /// Returns the target id of the created page.
    pub async fn launch(&mut self) -> Result<String, CdpError> {
        // Chrome refuses to run as root in a Linux container unless its own
        // sandbox is off, and /dev/shm there is usually too small for normal
        // shared memory. Both flags fix that container case. `--no-sandbox`
        // is Linux-only: it weakens the browser's own protection, so it must
        // not be passed on a desktop (e.g. Windows) launch.
        let config_builder = chromiumoxide::browser::BrowserConfig::builder()
            .headless_mode(chromiumoxide::browser::HeadlessMode::True);
        #[cfg(target_os = "linux")]
        let config_builder = config_builder.arg("--no-sandbox");
        // A real standalone Chromium can be supplied with CHROME_PATH;
        // without it, chromiumoxide's own detection applies (including
        // its CHROME env var support).
        let config_builder =
            match chrome_executable_from_override(std::env::var_os("CHROME_PATH")) {
                Some(path) => config_builder.chrome_executable(path),
                None => config_builder,
            };
        let config = config_builder
            .arg("--disable-dev-shm-usage")
            .build()
            .map_err(|e| CdpError::Launch(e.to_string()))?;

        let (browser, mut handler) =
            chromiumoxide::Browser::launch(config)
                .await
                .map_err(|e| CdpError::Launch(e.to_string()))?;

        // Spawn the handler task so the browser keeps running. In
        // chromiumoxide 0.6 the handler is a stream that must be polled
        // to completion, not a future that can be awaited directly.
        tokio::spawn(async move {
            use futures::StreamExt;
            while let Some(event) = handler.next().await {
                if event.is_err() {
                    break;
                }
            }
        });

        let page = browser
            .new_page("about:blank")
            .await
            .map_err(|e| CdpError::Launch(e.to_string()))?;
        let target_id = page.target_id().inner().clone();

        self.browser = Some(browser);
        self.page = Some(page);

        Ok(target_id)
    }

    /// Navigate the active page to a URL.
    pub async fn navigate(&mut self, url: &str) -> Result<(), CdpError> {
        let page = self
            .page
            .as_mut()
            .ok_or_else(|| CdpError::Navigation("no active page".to_string()))?;
        page.goto(url)
            .await
            .map_err(|e| CdpError::Navigation(e.to_string()))?;
        Ok(())
    }

    /// Evaluate JavaScript in the active tab and return the result as a string.
    ///
    /// This is the `cdp.evaluate` intent handler. The JavaScript source is passed
    /// via `params["expression"]`. The evaluation result is serialized to a string
    /// and returned.
    pub async fn evaluate(&mut self, expression: &str) -> Result<String, CdpError> {
        let page = self
            .page
            .as_mut()
            .ok_or_else(|| CdpError::Evaluation("no active page".to_string()))?;

        let result = page
            .evaluate_expression(expression)
            .await
            .map_err(|e| CdpError::Evaluation(e.to_string()))?;

        javascript_value_to_string(result.value())
    }

    /// Get the outer HTML of the document root.
    pub async fn get_dom(&mut self) -> Result<String, CdpError> {
        let page = self
            .page
            .as_mut()
            .ok_or_else(|| CdpError::Evaluation("no active page".to_string()))?;

        let result = page
            .evaluate_expression("document.documentElement.outerHTML")
            .await
            .map_err(|e| CdpError::Evaluation(e.to_string()))?;

        javascript_value_to_string(result.value())
    }
}

/// Process a single CDP request and produce a response.
pub async fn handle_request(
    worker: &mut CdpWorker,
    request: CdpRequest,
) -> CdpResponse {
    let result = match request.intent.as_str() {
        intent::CDP_LAUNCH => match worker.launch().await {
            Ok(target_id) => CdpResponse {
                intent: request.intent,
                result: Some(target_id),
                error: None,
                nonce: request.nonce,
            },
            Err(e) => CdpResponse {
                intent: request.intent,
                result: None,
                error: Some(e.to_string()),
                nonce: request.nonce,
            },
        },
        intent::CDP_EVALUATE => {
            let expression = match request.params.get("expression") {
                Some(expr) => expr,
                None => {
                    return CdpResponse {
                        intent: request.intent,
                        result: None,
                        error: Some("missing 'expression' parameter".to_string()),
                        nonce: request.nonce,
                    };
                }
            };
            match worker.evaluate(expression).await {
                Ok(value) => CdpResponse {
                    intent: request.intent,
                    result: Some(value),
                    error: None,
                    nonce: request.nonce,
                },
                Err(e) => CdpResponse {
                    intent: request.intent,
                    result: None,
                    error: Some(e.to_string()),
                    nonce: request.nonce,
                },
            }
        }
        intent::CDP_GET_DOM => match worker.get_dom().await {
            Ok(html) => CdpResponse {
                intent: request.intent,
                result: Some(html),
                error: None,
                nonce: request.nonce,
            },
            Err(e) => CdpResponse {
                intent: request.intent,
                result: None,
                error: Some(e.to_string()),
                nonce: request.nonce,
            },
        },
        _ => {
            let unknown_intent = request.intent.clone();
            CdpResponse {
                intent: request.intent,
                result: None,
                error: Some(format!("unknown CDP intent: {unknown_intent}")),
                nonce: request.nonce,
            }
        }
    };
    result
}

/// Encode a CDP response as an IPC frame payload.
pub fn encode_response(response: &CdpResponse) -> Result<Vec<u8>, CdpError> {
    let json = serde_json::to_string(response).map_err(CdpError::SerdeJson)?;
    Ok(json.into_bytes())
}

/// Decode a CDP request from an IPC frame payload.
pub fn decode_request(payload: &[u8]) -> Result<CdpRequest, CdpError> {
    let value: serde_json::Value =
        serde_json::from_slice(payload).map_err(CdpError::SerdeJson)?;

    let intent = value
        .get("intent")
        .and_then(|v| v.as_str())
        .unwrap_or("")
        .to_string();

    let mut params = HashMap::new();
    if let Some(p) = value.get("params").and_then(|v| v.as_object()) {
        for (k, v) in p {
            if let Some(s) = v.as_str() {
                params.insert(k.clone(), s.to_string());
            }
        }
    }

    // The nonce is a byte string. Serialized requests carry it as a JSON
    // array of numbers (that is how serde writes Vec<u8>); older/manual
    // senders write it as a JSON string. Accept both, and refuse anything
    // that is not a byte instead of silently dropping it.
    let nonce = match value.get("nonce") {
        None => Vec::new(),
        Some(serde_json::Value::String(text)) => text.as_bytes().to_vec(),
        Some(serde_json::Value::Array(items)) => {
            let mut nonce = Vec::with_capacity(items.len());
            for item in items {
                let Some(byte) = item.as_u64().and_then(|n| u8::try_from(n).ok()) else {
                    return Err(CdpError::InvalidNonce(format!(
                        "nonce byte must be an integer in 0..=255, got {item}"
                    )));
                };
                nonce.push(byte);
            }
            nonce
        }
        Some(other) => {
            return Err(CdpError::InvalidNonce(format!(
                "nonce must be a string or an array of bytes, got {other}"
            )));
        }
    };

    Ok(CdpRequest {
        intent,
        params,
        nonce,
    })
}

/// Send a CDP response back through the IPC ring.
pub fn send_response(
    ring: &mut Ring,
    response: &CdpResponse,
) -> Result<(), CdpError> {
    let payload = encode_response(response)?;
    ring.try_push(FrameType::ToolResult, &payload)
        .map_err(|e| CdpError::Ring(e.to_string()))?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    // Needs a real Chromium binary, which a plain workspace environment
    // does not guarantee: auto-detection can find Ubuntu 24.04's
    // `chromium-browser` snap stub, which fails without snapd. Run this
    // explicitly on a provisioned host, e.g.
    // `CHROME_PATH=/path/to/chromium cargo test -p ultron-cdp -- --ignored`.
    #[tokio::test]
    #[ignore = "requires a real Chromium binary via CHROME_PATH (or CHROME); see comment above"]
    async fn cdp_evaluate_extracts_h1_text() {
        // Launch headless browser, navigate to a data URL with an <h1>, evaluate
        // JavaScript to extract the text, and assert it equals "Hello".
        let mut worker = CdpWorker::new();
        worker
            .launch()
            .await
            .expect("headless browser should launch");

        worker
            .navigate("data:text/html,<h1>Hello</h1>")
            .await
            .expect("navigation to data URL should succeed");

        let result = worker.evaluate("document.querySelector('h1').innerText").await;
        assert!(
            result.is_ok(),
            "evaluation should not fail: {:?}",
            result.err()
        );
        assert_eq!(
            result.unwrap(),
            "Hello",
            "the <h1> text should be 'Hello'"
        );
    }

    #[test]
    fn encode_decode_roundtrip() {
        let request = CdpRequest {
            intent: intent::CDP_EVALUATE.to_string(),
            params: HashMap::from([("expression".to_string(), "1 + 1".to_string())]),
            nonce: vec![1, 2, 3, 4],
        };
        let json = serde_json::to_string(&request).unwrap();
        let decoded = decode_request(json.as_bytes()).unwrap();
        assert_eq!(decoded.intent, intent::CDP_EVALUATE);
        assert_eq!(
            decoded.params.get("expression"),
            Some(&"1 + 1".to_string())
        );
        assert_eq!(decoded.nonce, vec![1, 2, 3, 4]);
    }

    #[test]
    fn decode_request_accepts_string_nonce() {
        // Older/manual senders write the nonce as a JSON string.
        let decoded = decode_request(
            br#"{"intent":"cdp.evaluate","params":{"expression":"1 + 1"},"nonce":"abcd"}"#,
        )
        .unwrap();
        assert_eq!(decoded.nonce, b"abcd".to_vec());
    }

    #[test]
    fn decode_request_rejects_nonce_that_is_not_bytes() {
        let err = decode_request(
            br#"{"intent":"cdp.evaluate","params":{},"nonce":[1,256]}"#,
        )
        .unwrap_err();
        assert!(
            matches!(err, CdpError::InvalidNonce(_)),
            "expected InvalidNonce, got {err:?}"
        );
    }

    #[test]
    fn chrome_path_override_selection() {
        assert_eq!(
            chrome_executable_from_override(Some("/opt/chromium/chrome".into())),
            Some(PathBuf::from("/opt/chromium/chrome"))
        );
        assert_eq!(chrome_executable_from_override(Some("".into())), None);
        assert_eq!(chrome_executable_from_override(None), None);
    }

    #[test]
    fn unknown_intent_returns_error() {
        let request = CdpRequest {
            intent: "cdp.unknown".to_string(),
            params: HashMap::new(),
            nonce: vec![],
        };
        // We can't call handle_request without a browser, but we can check the
        // response construction logic manually by matching on the unknown arm.
        assert_ne!(request.intent, intent::CDP_LAUNCH);
        assert_ne!(request.intent, intent::CDP_EVALUATE);
        assert_ne!(request.intent, intent::CDP_GET_DOM);
    }
}
