"""What a client can have changed on a finished site: the model fills in one of these, code carries it out."""
from typing import Annotated, Literal

from pydantic import BaseModel, Field

LOOKS = Literal["larger heading", "smaller heading", "heading centred", "heading on the left", "larger text", "smaller text", "text centred",
                "more space between the items", "less space between the items", "more empty space above and below", "less empty space above and below",
                "dark background", "light background", "grey background", "brand colour background",
                "photos all on the left", "photos all on the right", "1 column", "2 columns", "3 columns", "4 columns"]
FEATURES = Literal["menu bar stays visible while scrolling", "menu bar lies over the top photo", "photo names under the gallery photos",
                   "gallery photo opens large on click", "gallery is swiped sideways on phones"]


class Words(BaseModel):
    do: Literal["change words"]
    text: str = Field(description="which text, one of the listed names")
    new: str = Field(min_length=1, max_length=600, description="the new words, exactly as the owner gave them")


class Move(BaseModel):
    do: Literal["move section"]
    section: str
    place: Literal["directly before", "directly after"]
    other: str


class Remove(BaseModel):
    do: Literal["remove section"]
    section: str


class Look(BaseModel):
    do: Literal["change look"]
    section: str
    look: LOOKS


class MainColour(BaseModel):
    do: Literal["change the main colour"]
    colour: str = Field(pattern=r"^#[0-9A-Fa-f]{6}$", description="the new colour as #rrggbb; the owner's own code when they gave one")


class Feature(BaseModel):
    do: Literal["switch feature"]
    feature: FEATURES
    on: bool


class Button(BaseModel):
    do: Literal["add second button at the top"]
    label: str = Field(min_length=1, max_length=40)
    goes_to: str


class AboutPhoto(BaseModel):
    do: Literal["photo beside the About text"]
    photo: str


class Step(BaseModel):
    title: str = Field(min_length=1, max_length=80)
    detail: str = Field(default="", max_length=300, description="only what the owner said about this step, else empty")


class Steps(BaseModel):
    do: Literal["add section with numbered steps"]
    headline: str = Field(min_length=1, max_length=80)
    steps: list[Step] = Field(min_length=2, max_length=8)
    place: Literal["directly before", "directly after"]
    other: str


class Price(BaseModel):
    do: Literal["change a price"]
    item: str
    price: str = Field(min_length=1, max_length=40, description="the new price as the owner wrote it")


class OffTheList(BaseModel):
    do: Literal["take an item off the list"]
    item: str


class Other(BaseModel):
    do: Literal["none of these"]
    request: str = Field(description="the part of the request that no listed change can do, in the owner's words")


Change = Annotated[Words | Move | Remove | Look | MainColour | Feature | Button | AboutPhoto | Steps | Price | OffTheList | Other, Field(discriminator="do")]


class ChangePlan(BaseModel):
    changes: list[Change] = Field(min_length=1, max_length=6)
