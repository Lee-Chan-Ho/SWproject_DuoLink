"""Versioned rules for duolink_final only; never applied to legacy scenarios."""
from typing import Literal, Annotated
import re
from pydantic import Field, StringConstraints, model_validator
from app.schemas.game import StrictModel

Key = Annotated[str, StringConstraints(pattern=r'^[a-z][a-z0-9_]{0,63}$')]
Pattern = Annotated[str, StringConstraints(min_length=1, max_length=240)]
FACTS = {'project_solution','personal_meeting','feelings_shared','job_known','graduated','conflict','future_agreed','maintaining','past_disclosed','improved'}
SOCIAL_KINDS = {'ordinary_chat','compliment','share_interest','listen_to_concern','respect_opinion','remember_information','solve_problem_together','keep_promise','support_career','meaningful_date','sincere_apology','mild_rudeness','ignore_concern','selfish_behavior','insult','break_promise','verified_lie','career_coercion','ignore_refusal','severe_breach_of_trust'}
ACTIONS = {'NONE','BOND','HURT','INVITE','OFFER','ACCEPT','DECLINE','MOVE','CONFESS','BREAKUP','PROPOSE','FINISH','EVENT','SUB_EVENT','SOCIAL','SHARE_FEELINGS','RESOLVE_CONFLICT','AGREE_FUTURE','CANCEL_FUTURE','CONTACT','DISCLOSE'}

class Delta(StrictModel):
    affection: int = Field(ge=-100, le=100)
    trust: int = Field(ge=-100, le=100)

class FinalOutcome(StrictModel):
    canonical_reply: str | None = Field(default=None,min_length=1,max_length=300)
    patterns: list[Pattern] = Field(min_length=1)
    reward: Delta
    require: list[Key] = Field(default_factory=list)
    flags: dict[Key,bool] = Field(default_factory=dict)
    reaction_accept: bool = False
    statuses: list[Literal['NEW','ACQUAINTED','FRIENDS','DATING','BROKEN_UP','ENGAGED']] = Field(default_factory=list)
    reward_group: Key | None = None
    @model_validator(mode='after')
    def evidence(self):
        if not set(self.require)<=FACTS or not set(self.flags)<=FACTS: raise ValueError('unknown final fact')
        for p in self.patterns: re.compile(p)
        return self

class FinalEvent(StrictModel):
    kind: Literal['main','sub']
    chapter: int | None = Field(default=None,ge=1,le=6)
    chapters: list[int] = Field(min_length=1)
    day: int = Field(default=0,ge=0,le=3000)
    outcomes: dict[Key,FinalOutcome] = Field(min_length=1)
    positive: Key
    min_trust: int = Field(default=0,ge=0,le=100)
    required_events: list[Key] = Field(default_factory=list)
    birthday_scene: bool = False
    remote: bool = False
    @model_validator(mode='after')
    def bounds(self):
        if len(self.chapters)!=len(set(self.chapters)) or not set(self.chapters)<=set(range(1,7)): raise ValueError('invalid final chapters')
        if self.positive not in self.outcomes: raise ValueError('missing positive outcome')
        if self.kind=='main' and (self.chapter is None or self.chapters!=[self.chapter]): raise ValueError('main chapter mismatch')
        if self.kind=='sub' and self.chapter is not None: raise ValueError('sub cannot own a chapter')
        return self

class Chapter(StrictModel):
    number: int = Field(ge=1,le=6)
    title: str = Field(min_length=1,max_length=100)
    main_events: list[Key] = Field(min_length=1)

class PlaceRule(StrictModel):
    chapters: list[int] = Field(min_length=1)
    mode: Literal['together','remote'] = 'together'
    @model_validator(mode='after')
    def bounds(self):
        if len(set(self.chapters))!=len(self.chapters) or not set(self.chapters)<=set(range(1,7)): raise ValueError('invalid place chapters')
        return self

class SocialRule(StrictModel):
    patterns: list[Pattern] = Field(min_length=1)
    reward: Delta
    evidence: Literal['none','promise_fulfilled','promise_expired','promise_denial','fault','refusal','repeated_fault'] = 'none'
    @model_validator(mode='after')
    def valid_regex(self):
        for p in self.patterns: re.compile(p)
        return self

class CGRule(StrictModel):
    events: list[Key] = Field(default_factory=list)
    locations: list[Key] = Field(min_length=1)
    outcomes: list[Key] = Field(default_factory=list)
    ending: Literal['NORMAL','BAD','HAPPY'] | None = None

class FinalPolicy(StrictModel):
    schema_version: Literal[1]
    scenario_id: Literal['duolink_final']
    chapters: list[Chapter] = Field(min_length=6,max_length=6)
    events: dict[Key,FinalEvent]
    places: dict[Key,PlaceRule]
    social: dict[Key,SocialRule]
    friends_threshold: int = Field(default=60,ge=0,le=100)
    dating_threshold: int = Field(default=70,ge=0,le=100)
    engaged_threshold: int = Field(default=85,ge=0,le=100)
    reward_window: int = Field(default=6,ge=1,le=20)
    category_quota_per_chapter: int = Field(default=2,ge=1,le=3)
    appearance_id: Key
    outfits: list[Key]
    cgs: dict[Key,CGRule]
    @model_validator(mode='after')
    def complete(self):
        if [c.number for c in self.chapters]!=list(range(1,7)): raise ValueError('six ordered unique chapters required')
        mains=[e for c in self.chapters for e in c.main_events]
        if len(mains)!=18 or len(set(mains))!=18: raise ValueError('18 unique main events required')
        if set(mains)!={k for k,e in self.events.items() if e.kind=='main'} or sum(e.kind=='sub' for e in self.events.values())!=12: raise ValueError('main/sub event inventory mismatch')
        if len(self.places)!=8 or set(self.social)!=SOCIAL_KINDS: raise ValueError('place/social policy incomplete')
        for c in self.chapters:
            if any(self.events[k].chapter!=c.number for k in c.main_events): raise ValueError('chapter event mismatch')
        if not 0<=self.friends_threshold<=self.dating_threshold<=self.engaged_threshold<=100: raise ValueError('invalid final relationship thresholds')
        if len(self.outfits)!=len(set(self.outfits)): raise ValueError('duplicate outfit')
        return self
