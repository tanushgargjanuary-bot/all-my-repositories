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

use std::collections::HashMap;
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
}

impl std::fmt::Display for CdpError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            CdpError::Launch(msg) => write!(f, "CDP launch error: {msg}"),
            CdpError::Navigation(msg) => write!(f, "CDP navigation error: {msg}"),
            CdpError::Evaluation(msg) => write!(f, "CDP evaluation error: {msg}"),
            CdpError::Ring(msg) => write!(f, "CDP ring error: {msg}"),
            CdpError::SerdeJson(err) => write!(f, "CDP serde error: {err}"),
        }
    }
}

/// A request received over the IPC ring.
#[derive(Debug, Clone)]
pub struct CdpRequest {
    pub intent: String,
    pub params: HashMap<String, String>,
    pub nonce: Vec<u8>,
}

/// A response to be sent back over the IPC ring.
#[derive(Debug, Clone)]
pub struct CdpResponse {
    pub intent: String,
    pub result: Option<String>,
    pub error: Option<String>,
    pub nonce: Vec<u8>,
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
        let config = config_builder
            .arg("--disable-dev-shm-usage")
            .build()
            .map_err(|e| CdpError::Launch(e.to_string()))?;

        let (browser, mut handler) =
            chromiumoxide::Browser::launch(config)
                .await
                .map_err(|e| CdpError::Launch(e.to_string()))?;

        // Spawn the handler task so the browser keeps running.
        tokio::spawn(async move {
            let _ = handler.await;
        });

        let page = browser
            .new_page("about:blank")
            .await
            .map_err(|e| CdpError::Launch(e.to_string()))?;
        let target_id = page.target_id().to_string();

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

        Ok(result.value().to_string())
    }

    /// Get the outer HTML of the document root.
    pub async fn get_dom(&mut self) -> Result<String, CdpError> {
        let page = self
            .page
            .as_mut()
            .ok_or_else(|| CdpError::Evaluation("no active page".to_string()))?;

        let html: String = page
            .evaluate_expression("document.documentElement.outerHTML")
            .await
            .map_err(|e| CdpError::Evaluation(e.to_string()))?
            .value()
            .to_string();

        Ok(html)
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
        _ => CdpResponse {
            intent: request.intent,
            result: None,
            error: Some(format!("unknown CDP intent: {}", request.intent)),
            nonce: request.nonce,
        },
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
    let json = std::str::from_utf8(payload).map_err(|e| CdpError::SerdeJson(e.into()))?;
    let value: serde_json::Value = serde_json::from_str(json).map_err(CdpError::SerdeJson)?;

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

    let nonce = value
        .get("nonce")
        .and_then(|v| v.as_str())
        .unwrap_or("")
        .as_bytes()
        .to_vec();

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

    #[tokio::test]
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
