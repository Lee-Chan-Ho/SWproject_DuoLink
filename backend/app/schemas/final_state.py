"""Internal extension; public GameState/TurnResult DTOs stay unchanged."""
from typing import Literal
from pydantic import Field, StringConstraints, model_validator
from typing import Annotated
from app.schemas.game import GameState, StrictModel
from app.schemas.director import DirectorProposal
from app.schemas.final_policy import FACTS, ACTIONS
from app.schemas.final_discussion import DiscussionProposal, DiscussionState

Short = Annotated[str,StringConstraints(strip_whitespace=True,min_length=1,max_length=100)]
class PlayerProfile(StrictModel):
    name: Annotated[str,StringConstraints(strip_whitespace=True,min_length=1,max_length=30)]
    gender: Literal['male','female','nonbinary','undisclosed'] = 'undisclosed'
    age: int = Field(default=23,ge=18,le=120)
    year: Literal[4] = 4
    semester: Literal[2] = 2
    major: Short | None = None
    career_goal: Annotated[str,StringConstraints(strip_whitespace=True,min_length=1,max_length=160)] | None = None
    introduction: Annotated[str,StringConstraints(strip_whitespace=True,min_length=1,max_length=500)] | None = None
    @model_validator(mode='after')
    def no_control(self):
        if any(isinstance(v,str) and any(ord(c)<32 for c in v) for v in self.model_dump().values()): raise ValueError('profile control characters forbidden')
        return self

class SharedPromise(StrictModel):
    accepted: bool = False
    target_id: str
    status: Literal['PROPOSED','ACCEPTED','FULFILLED','CANCELLED','EXPIRED']
    created_day: int = Field(ge=0)
    deadline: int = Field(ge=0)

ProjectActor = Literal['player', 'character', 'shared']
ProjectTask = Literal['research', 'presentation', 'design', 'writing']
ProjectTopic = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=64)]


class ProjectAgreement(StrictModel):
    roles: dict[ProjectActor, ProjectTask] = Field(default_factory=dict)
    topic: ProjectTopic | None = None
    roles_source: str | None = None
    topic_source: str | None = None


class ProjectDiscussion(StrictModel):
    proposed_roles: dict[ProjectActor, ProjectTask] = Field(default_factory=dict)
    proposed_topic: ProjectTopic | None = None
    roles_proposal_source: str | None = None
    topic_proposal_source: str | None = None
    confirmed: ProjectAgreement = Field(default_factory=ProjectAgreement)


class SceneProgress(StrictModel):
    phase: Literal['INTRODUCED','WORKING','READY','PERFORMING','COMPLETED'] = 'INTRODUCED'
    introduced_source: str
    player_sources: list[str] = Field(default_factory=list,max_length=16)
    character_sources: list[str] = Field(default_factory=list,max_length=16)
    work_evidence: list[str] = Field(default_factory=list,max_length=8)
    awaiting: Literal['WORK','REVIEW','PARTICIPATE'] | None = None
    deferred: bool = False
    last_source: str | None = None
    last_action: str | None = None
    last_result: str | None = None
    intent: Literal['PROCEED','PAUSE','FREE_CHAT'] = 'FREE_CHAT'
    blocked_reason: str | None = None
    progress_requests: int = Field(default=0,ge=0)
    last_progress_turn: int = Field(default=0,ge=0)
    last_observed_source: str | None = None


class FinalRuntime(StrictModel):
    # Presentation hint only. Replaced each turn, never a fact or Memory.
    narration_mood: Literal['QUIET_PAUSE'] | None = None
    opening_reply: str = '아, 안녕하세요. 혹시 이번 교양 수업 3조 맞으세요? 저는 한서윤이에요. 같이 앉으실래요?'
    profile: PlayerProfile | None = None
    known_profile: dict[str,str] = Field(default_factory=dict)
    disclosure_sources: dict[str,str] = Field(default_factory=dict)
    disclosure_message_ids: dict[str,int] = Field(default_factory=dict)
    chapter: int = Field(default=1,ge=1,le=6)
    day: int = Field(default=0,ge=0,le=3000)
    turn_index: int = Field(default=0,ge=0)
    ever_dated: bool = False
    dating_day: int | None = Field(default=None,ge=0)
    facts: dict[str,bool] = Field(default_factory=dict)
    reward_ledger: list[str] = Field(default_factory=list)
    reward_groups: list[str] = Field(default_factory=list)
    social_recent: dict[str,int] = Field(default_factory=dict)
    social_counts: dict[str,int] = Field(default_factory=dict)
    social_texts: list[str] = Field(default_factory=list)
    progress_epoch: int = Field(default=0,ge=0)
    last_confession_epoch: int | None = Field(default=None,ge=0)
    last_proposal_epoch: int | None = Field(default=None,ge=0)
    relationship_attempts: list[dict[str,str]] = Field(default_factory=list)
    future_records: list[dict[str,str]] = Field(default_factory=list)
    promises: dict[str,SharedPromise] = Field(default_factory=dict)
    faults: dict[str,str] = Field(default_factory=dict)
    apologized: list[str] = Field(default_factory=list)
    refusals: dict[str,str] = Field(default_factory=dict)
    last_event_id: str | None = None
    last_outcome: str | None = None
    last_scene_version: int = Field(default=0,ge=0)
    remote: bool = False
    interrupted_event: str | None = None
    project: ProjectDiscussion = Field(default_factory=ProjectDiscussion)
    discussion: DiscussionState = Field(default_factory=DiscussionState)
    progression: dict[str,SceneProgress] = Field(default_factory=dict)
    @model_validator(mode='after')
    def references(self):
        if not set(self.facts)<=FACTS: raise ValueError('unknown runtime fact')
        if len(self.reward_ledger)!=len(set(self.reward_ledger)) or len(self.reward_groups)!=len(set(self.reward_groups)): raise ValueError('duplicate reward receipt')
        if not set(self.known_profile)<=set(PlayerProfile.model_fields) or set(self.known_profile)!=set(self.disclosure_sources): raise ValueError('invalid disclosed profile facts')
        return self

class FinalGameState(GameState):
    world_id: Literal['duolink_final'] = 'duolink_final'
    scenario_version: Literal[1] = 1
    final_story: FinalRuntime
    @model_validator(mode='after')
    def relationship_history(self):
        relationship=self.relationships[self.scene.character_id]
        if relationship.status in {'DATING','ENGAGED','BROKEN_UP'} and not self.final_story.ever_dated: raise ValueError('relationship requires actual dating history')
        if self.story.ending_id=='NORMAL' and self.final_story.ever_dated: raise ValueError('normal ending cannot follow dating')
        if self.story.ending_id=='HAPPY' and (relationship.status!='ENGAGED' or not self.final_story.facts.get('future_agreed')): raise ValueError('happy ending lacks mutual future agreement')
        return self

class FinalAction(StrictModel):
    type: Literal['NONE','BOND','HURT','INVITE','OFFER','ACCEPT','DECLINE','MOVE','CONFESS','BREAKUP','PROPOSE','FINISH','EVENT','SUB_EVENT','SOCIAL','SHARE_FEELINGS','RESOLVE_CONFLICT','AGREE_FUTURE','CANCEL_FUTURE','CONTACT','DISCLOSE']
    target_id: str | None = Field(max_length=64)
    @model_validator(mode='after')
    def supported(self):
        if self.type not in ACTIONS: raise ValueError('unknown final action')
        return self

class FinalProposal(DirectorProposal):
    narration_mood: Literal['QUIET_PAUSE'] | None = None
    # Internal final-story extension only; legacy StoryAIResponse and wire DTOs
    # keep their existing enums. Older CHAT/DECLINE/OTHER proposals still parse.
    player_intent: Literal['CHAT','ASK','INVITE','ACCEPT','DECLINE','MOVE','CONFESS','BREAKUP','PROPOSE','SHARE_FEELINGS','RESOLVE_CONFLICT','AGREE_FUTURE','CANCEL_FUTURE','MEMORY','OTHER']
    action: FinalAction
    social_kind: str | None = Field(default=None,max_length=64)
    evidence_id: str | None = Field(default=None,max_length=64)
    discussion: DiscussionProposal | None = None

class ProfileUpdate(StrictModel):
    request_id: str = Field(min_length=1,max_length=64,pattern=r'^[A-Za-z0-9_-]+$')
    expected_state_version: int = Field(ge=0)
    profile: PlayerProfile

class ProfileResult(StrictModel):
    state_version: int
    profile: PlayerProfile

class FinalSnapshot(StrictModel):
    opening_reply: str
    chapter_title: str
    location_name: str
    character_name: str
    situation: str | None
    session_id: str
    state_version: int = Field(ge=0)
    scenario_version: Literal[1]
    scenario_digest: str
    profile: PlayerProfile | None
    chapter: int = Field(ge=1,le=6)
    day: int = Field(ge=0)
    ever_dated: bool
    known_profile: dict[str,str]
    confirmed_facts: dict[str,bool]
    event_results: dict[str,str]
    reward_receipts: list[str]
    future_records: list[dict[str,str]]
    relationship_attempts: list[dict[str,str]]
    promises: dict[str,SharedPromise]
    scene_mapping: dict
    story_context: dict
