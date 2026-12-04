use super::*;
use codex_prompts::render_model_instructions;
use codex_protocol::models::BASE_INSTRUCTIONS_DEFAULT;
use pretty_assertions::assert_eq;

#[tokio::test]
async fn bundled_catalog_uses_canonical_base_without_synthetic_fallback() {
    let bundled = crate::bundled_models_response().expect("shipped catalog must parse");
    assert!(!bundled.models.is_empty());
    for model in &bundled.models {
        assert!(
            render_model_instructions(model) == BASE_INSTRUCTIONS_DEFAULT,
            "{} must use the canonical base",
            model.slug
        );
    }
    let original = bundled
        .models
        .into_iter()
        .find(|model| model.slug == "gpt-6.1-sol")
        .expect("known bundled model");
    let manager = OpenAiModelsManager::new_without_cache(
        TestModelsEndpoint::new(Vec::new()),
        /*auth_manager*/ None,
    );
    let selected = manager
        .get_model_info(&original.slug, &ModelsManagerConfig::default())
        .await;
    assert_eq!(selected.origin, ModelOrigin::Bundled);
    assert_eq!(*selected.model, original);
}

#[tokio::test]
async fn default_base_preserves_raw_catalog_metadata_and_local_overrides() {
    let home = tempdir().unwrap();
    let mut original = crate::bundled_models_response()
        .unwrap()
        .models
        .into_iter()
        .find(|model| model.slug == "gpt-6.1-sol")
        .unwrap();
    original.slug = "provider-model".to_string();
    original.context_window = Some(123_456);
    original.supports_image_detail_original = true;
    original
        .model_messages
        .as_mut()
        .unwrap()
        .instructions_template = Some("provider behavioral defaults".to_string());
    let endpoint = TestModelsEndpoint::new(vec![vec![original.clone()]]);
    let manager = openai_manager_for_tests(home.path().into(), endpoint.clone());
    manager
        .list_models(RefreshStrategy::Online, DEFAULT_HTTP_CLIENT_FACTORY)
        .await;

    let mut expected = original.clone();
    expected
        .model_messages
        .as_mut()
        .unwrap()
        .instructions_template = Some(BASE_INSTRUCTIONS_DEFAULT.to_string());
    for manager in [
        manager,
        openai_manager_for_tests(home.path().into(), endpoint.clone()),
    ] {
        manager
            .list_models(RefreshStrategy::Offline, DEFAULT_HTTP_CLIENT_FACTORY)
            .await;
        let selected = manager
            .get_model_info("provider-model", &ModelsManagerConfig::default())
            .await;
        assert_eq!(selected.origin, ModelOrigin::Provider);
        assert!(
            render_model_instructions(&selected) == BASE_INSTRUCTIONS_DEFAULT,
            "default provider base must be normalized"
        );
        assert_eq!(*selected.model, expected);
        assert_eq!(
            render_model_instructions(&selected),
            BASE_INSTRUCTIONS_DEFAULT
        );
        assert!(manager.get_remote_models().await.contains(&original));

        for text in ["explicit instructions", ""] {
            let config = ModelsManagerConfig {
                base_instructions: Some(text.to_string()),
                ..Default::default()
            };
            let overridden = manager.get_model_info("provider-model", &config).await;
            assert_eq!(render_model_instructions(&overridden), text);
        }
    }
    assert_eq!(endpoint.fetch_count(), 1);
}

#[tokio::test]
async fn explicit_file_and_live_or_cached_url_keep_their_base() {
    let home = tempdir().unwrap();
    let original = remote_model("custom-model", "Custom", 0);
    let file = static_manager_for_tests(ModelsResponse {
        models: vec![original.clone()],
    });
    let endpoint = TestModelsEndpoint::new(vec![vec![original.clone()]]);
    let live =
        openai_manager_for_tests(home.path().into(), endpoint.clone()).with_provider_catalog();
    live.list_models(RefreshStrategy::Online, DEFAULT_HTTP_CLIENT_FACTORY)
        .await;
    let cached =
        openai_manager_for_tests(home.path().into(), endpoint.clone()).with_provider_catalog();
    cached
        .list_models(RefreshStrategy::Offline, DEFAULT_HTTP_CLIENT_FACTORY)
        .await;

    for manager in [&file as &dyn ModelsManager, &live, &cached] {
        let selected = manager
            .get_model_info("custom-model", &ModelsManagerConfig::default())
            .await;
        assert_eq!(*selected.model, original);
        assert_eq!(render_model_instructions(&selected), "base instructions");
    }
    assert_eq!(endpoint.fetch_count(), 1);
}
