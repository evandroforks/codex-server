//! Tracks spawn model choices across requests. Inline context compares the rendered
//! listing. On-demand lookup compares the full listing and only announces changes.

use super::PreviousSectionState;
use super::SectionTransition;
use super::WorldStateHash;
use super::WorldStateSection;
use super::WorldStateUpdate;
use crate::agent::child_config::model_supports_multi_agent_backend;
use crate::context::ContextualUserFragment;
use crate::context::environment_context::push_xml_escaped_text;
use codex_protocol::models::ContentItem;
use codex_protocol::models::ContentItemKind;
use codex_protocol::models::ContentItemMetadata;
use codex_protocol::models::ContentItemNamespace;
use codex_protocol::models::input_text;
use codex_protocol::openai_models::ModelPreset;
use codex_protocol::protocol::MultiAgentVersion;

// Bound descriptive prose without dropping model identifiers or capabilities.
const MAX_DESCRIPTION_CHARS: usize = 250;

/// The current model choices, or an empty catalog to invalidate a retained listing.
#[derive(Clone, Default)]
pub(crate) struct ModelCatalogState {
    catalog: String,
    namespace: Option<ContentItemNamespace>,
}

impl ModelCatalogState {
    pub(crate) fn new(models: &[ModelPreset], multi_agent_version: MultiAgentVersion) -> Self {
        let mut catalog = String::new();
        let mut models = models
            .iter()
            .filter(|model| model.show_in_picker)
            .filter(|model| model_supports_multi_agent_backend(model, multi_agent_version))
            .collect::<Vec<_>>();
        // Stabilize the choices independently of their picker ordering.
        models.sort_by(|left, right| left.model.cmp(&right.model));
        if models.is_empty() {
            catalog.push_str("No picker-visible model overrides are currently loaded.\n");
        }
        for model in models {
            let mut line = format!("- `{}`: ", model.model);
            line.extend(model.description.chars().take(MAX_DESCRIPTION_CHARS));
            if model.description.chars().count() > MAX_DESCRIPTION_CHARS {
                line.push('…');
            }
            if !model.supported_reasoning_efforts.is_empty() {
                line.push_str(" Reasoning efforts: ");
                for (index, preset) in model.supported_reasoning_efforts.iter().enumerate() {
                    if index > 0 {
                        line.push_str(", ");
                    }
                    line.push_str(preset.effort.as_str());
                    if preset.effort == model.default_reasoning_effort {
                        line.push_str(" (default)");
                    }
                }
                line.push('.');
            }
            if !model.service_tiers.is_empty() {
                line.push_str(" Service tiers: ");
                for (index, tier) in model.service_tiers.iter().enumerate() {
                    if index > 0 {
                        line.push_str(", ");
                    }
                    line.push_str(tier.id.as_str());
                }
                line.push('.');
            }
            let mut escaped = String::new();
            push_xml_escaped_text(&mut escaped, &line);
            catalog.push_str(&escaped);
            catalog.push('\n');
        }
        Self {
            catalog,
            namespace: None,
        }
    }

    pub(crate) fn with_namespace(mut self, namespace: Option<ContentItemNamespace>) -> Self {
        self.namespace = namespace;
        self
    }
}

impl ContextualUserFragment for ModelCatalogState {
    fn content_metadata(&self) -> ContentItemMetadata {
        ContentItemMetadata::tool(self.namespace.clone())
    }

    fn content_kind(&self) -> ContentItemKind {
        ContentItemKind("multi_agent.model_catalog".to_string())
    }

    fn role(&self) -> &'static str {
        "developer"
    }

    fn markers(&self) -> (&'static str, &'static str) {
        Self::type_markers()
    }

    fn type_markers() -> (&'static str, &'static str) {
        ("<model_catalog>", "</model_catalog>")
    }

    fn body(&self) -> ContentItem {
        input_text(if self.catalog.is_empty() {
            "\nThe previous spawn_agent model catalog no longer applies.\n".to_string()
        } else {
            format!("\n{}", self.catalog)
        })
    }
}

impl WorldStateSection for ModelCatalogState {
    const ID: &'static str = "model_catalog";
    type Snapshot = WorldStateHash;

    fn matches_legacy_fragment(role: &str, text: &str) -> bool {
        role == "developer" && Self::matches_text(text)
    }

    fn has_retained_fragment_matcher() -> bool {
        true
    }

    fn matches_retained_fragment(role: &str, text: &str) -> bool {
        Self::matches_legacy_fragment(role, text)
    }

    fn render_diff(
        &self,
        previous: PreviousSectionState<'_, Self::Snapshot>,
    ) -> SectionTransition<Self::Snapshot> {
        let current = WorldStateHash::from_fragment(self);
        if matches!(previous, PreviousSectionState::Known(previous) if previous == &current)
            || self.catalog.is_empty() && matches!(previous, PreviousSectionState::Absent)
        {
            return (Some(current), Vec::new());
        }
        (
            Some(current),
            vec![WorldStateUpdate::fragment(self.clone())],
        )
    }
}

/// Remember the full lookup result even when no developer message was needed.
#[derive(Clone)]
pub(crate) struct ModelCatalogChange(WorldStateHash);

impl ModelCatalogChange {
    pub(crate) fn new(listing: &str) -> Self {
        Self(WorldStateHash::from_text(listing))
    }
}

impl WorldStateSection for ModelCatalogChange {
    const ID: &'static str = "model_catalog_change";
    type Snapshot = WorldStateHash;

    fn render_diff(
        &self,
        previous: PreviousSectionState<'_, Self::Snapshot>,
    ) -> SectionTransition<Self::Snapshot> {
        let updates = if matches!(previous, PreviousSectionState::Known(old) if old != &self.0) {
            vec![WorldStateUpdate::fragment(self.clone())]
        } else {
            Vec::new()
        };
        (Some(self.0.clone()), updates)
    }
}

impl ContextualUserFragment for ModelCatalogChange {
    fn content_metadata(&self) -> ContentItemMetadata {
        ContentItemMetadata::tool(Some(ContentItemNamespace::Functions))
    }

    fn content_kind(&self) -> ContentItemKind {
        ContentItemKind("multi_agent.model_catalog_change".into())
    }

    fn role(&self) -> &'static str {
        "developer"
    }

    fn markers(&self) -> (&'static str, &'static str) {
        Self::type_markers()
    }

    fn type_markers() -> (&'static str, &'static str) {
        ("<model_catalog_change>", "</model_catalog_change>")
    }

    fn body(&self) -> ContentItem {
        input_text(
            "The subagent model catalog changed. Earlier listings are stale. Call list_agent_models for current choices before selecting an override.",
        )
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use pretty_assertions::assert_eq;

    fn models() -> Vec<ModelPreset> {
        (0..20)
            .map(|index| {
                let mut model = crate::test_support::all_model_presets()[0].clone();
                model.model = format!("catalog-model-{index}");
                model.description = "<&長い説明>".repeat(500);
                model.show_in_picker = true;
                model.multi_agent_version = None;
                model
            })
            .collect()
    }

    #[test]
    fn model_catalog_keeps_all_identifiers_with_long_descriptions() {
        let models = models();
        let state = ModelCatalogState::new(&models, MultiAgentVersion::V2);
        assert!(state.catalog.len() > 1_000);
        for model in &models {
            assert!(state.catalog.contains(&format!("- `{}`:", model.model)));
            let mut description = String::new();
            push_xml_escaped_text(
                &mut description,
                &model
                    .description
                    .chars()
                    .take(MAX_DESCRIPTION_CHARS)
                    .collect::<String>(),
            );
            assert!(state.catalog.contains(&format!("{description}…")));
        }
        assert_eq!(state.catalog.lines().count(), models.len());
    }

    #[test]
    fn model_catalog_preserves_backend_and_visibility_filters() {
        let mut models = models();
        models[0].show_in_picker = false;
        models[1].multi_agent_version = Some(MultiAgentVersion::Disabled);
        models[2].multi_agent_version = Some(MultiAgentVersion::V1);
        for version in [MultiAgentVersion::V1, MultiAgentVersion::V2] {
            let state = ModelCatalogState::new(&models, version);
            assert!(!state.catalog.contains("`catalog-model-0`"));
            assert_eq!(
                state.catalog.contains("`catalog-model-1`"),
                version == MultiAgentVersion::V1,
            );
            for model in &models[2..] {
                assert!(state.catalog.contains(&format!("`{}`", model.model)));
            }
        }
    }

    #[test]
    fn model_catalog_detects_late_model_changes_and_ignores_picker_order() {
        let mut models = models();
        let original = ModelCatalogState::new(&models, MultiAgentVersion::V2);
        let snapshot = WorldStateHash::from_fragment(&original);
        models.reverse();
        let reordered = ModelCatalogState::new(&models, MultiAgentVersion::V2);
        assert!(
            reordered
                .render_diff(PreviousSectionState::Known(&snapshot))
                .1
                .is_empty()
        );
        let previous_slug =
            std::mem::replace(&mut models[0].model, "replacement-model".to_string());
        let refreshed = ModelCatalogState::new(&models, MultiAgentVersion::V2);
        assert_eq!(
            refreshed
                .render_diff(PreviousSectionState::Known(&snapshot))
                .1
                .len(),
            1,
        );
        assert!(refreshed.catalog.contains("`replacement-model`"));
        assert!(!refreshed.catalog.contains(&format!("`{previous_slug}`")));
    }
}
