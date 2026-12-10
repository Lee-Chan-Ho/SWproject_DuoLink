"""Load complete, immutable-by-version scenario bundles at startup."""
import hashlib
import json
from pathlib import Path

from app.schemas.game import GameState, Relationship, Scene, Story
from app.schemas.scenario import ScenarioBundle


class ScenarioConfigError(ValueError):
    pass


class ScenarioUnavailable(Exception):
    pass


def read_json(path: Path):
    def unique(pairs):
        result = {}
        for k, v in pairs:
            if k in result:
                raise ValueError(f'duplicate JSON key: {k}')
            result[k] = v
        return result
    return json.loads(path.read_text(encoding='utf-8-sig'), object_pairs_hook=unique)


def fingerprint(bundle: ScenarioBundle) -> str:
    data = bundle.model_dump(mode='json')
    if data.get('final_policy') is None: data.pop('final_policy', None)
    # Keep original fingerprints for scenarios authored before optional policies.
    for event in data['events']:
        for outcome in event['outcomes']:
            if outcome.get('auto_complete_on') is None:
                outcome.pop('auto_complete_on', None)
    canonical = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(canonical.encode('utf-8')).hexdigest()


class ScenarioRegistry:
    def __init__(self, root: Path):
        self._bundles = {}
        root = Path(root)
        if not root.is_dir():
            raise ScenarioConfigError(f'scenario directory missing: {root}')
        for scenario_dir in sorted(root.iterdir()):
            if not scenario_dir.is_dir() or scenario_dir.name.startswith('.'):
                continue
            for version_dir in sorted(scenario_dir.iterdir()):
                if not version_dir.is_dir() or version_dir.name.startswith('.'):
                    continue
                try:
                    raw = {k: read_json(version_dir / f'{k}.json') for k in ('world', 'characters', 'locations', 'events', 'endings')}
                    policy=version_dir/'story_policy.json'
                    if policy.exists(): raw['final_policy']=read_json(policy)
                    bundle = ScenarioBundle.model_validate(raw)
                    from app.services.final_validation import validate_final_bundle
                    validate_final_bundle(bundle)
                    w = bundle.world
                    if scenario_dir.name != w.scenario_id or version_dir.name != str(w.scenario_version):
                        raise ValueError('directory and scenario identity/version mismatch')
                    self._bundles[(w.scenario_id, w.scenario_version)] = bundle
                except (OSError, ValueError) as exc:
                    raise ScenarioConfigError(f'{version_dir}: {exc}') from exc
        if not self._bundles:
            raise ScenarioConfigError('no scenario bundles found')

    def get(self, scenario_id: str, version: int | None = None) -> ScenarioBundle:
        if version is None:
            versions = [v for key, v in self._bundles if key == scenario_id]
            if not versions:
                raise ScenarioUnavailable(scenario_id)
            version = max(versions)
        bundle = self._bundles.get((scenario_id, version))
        if bundle is None:
            raise ScenarioUnavailable(scenario_id, version)
        return bundle.model_copy(deep=True)

    def for_state(self, state: GameState) -> ScenarioBundle:
        bundle = self.get(state.world_id, state.scenario_version)
        if state.scenario_digest is not None and fingerprint(bundle) != state.scenario_digest:
            raise ScenarioUnavailable('scenario version content changed')
        try:
            from app.services.final_validation import validate_final_state
            validate_final_state(bundle,state)
        except ValueError as exc:
            raise ScenarioUnavailable('invalid stored final state') from exc
        return bundle

    def initial_state(self, scenario_id: str, *, profile=None) -> GameState:
        bundle = self.get(scenario_id)
        w = bundle.world
        state = GameState(session_id='template', world_id=w.scenario_id,
                         scenario_version=w.scenario_version, scenario_digest=fingerprint(bundle),
                         scene=Scene(location_id=w.initial_location_id, character_id=w.initial_character_id),
                         story=Story(active_event_id=w.initial_event_id, event_status={
                             e.event_id: 'ACTIVE' if e.event_id == w.initial_event_id else 'LOCKED' for e in bundle.events}),
                         relationships={c.character_id: Relationship(affection=c.initial_affection, trust=c.initial_trust)
                                        for c in bundle.characters})
        if bundle.final_policy is not None:
            from app.schemas.final_state import FinalGameState,FinalRuntime
            return FinalGameState(**state.model_dump(),final_story=FinalRuntime(profile=profile))
        return state


def main():
    from app.config import get_scenario_path
    try:
        registry = ScenarioRegistry(get_scenario_path())
    except ScenarioConfigError as exc:
        raise SystemExit(str(exc)) from exc
    for scenario_id, version in sorted(registry._bundles):
        bundle = registry.get(scenario_id, version)
        print(f"{scenario_id} v{version}: {len(bundle.characters)} characters, "
              f"{len(bundle.locations)} locations, {len(bundle.events)} events, {len(bundle.endings)} endings")


if __name__ == '__main__':
    main()
