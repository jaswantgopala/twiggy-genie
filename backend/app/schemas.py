"""Shapes of the data we accept and return."""
from typing import Annotated

from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict, EmailStr, Field

from app.catalog import city_centres, load_restaurants
from app.rules import Diet, normalize_allergens

CITY_CENTRES = city_centres(load_restaurants())
DIET_WORDS = {"non-veg": "nonveg", "non_veg": "nonveg", "vegetarian": "veg"}


def _clean_diet(value: object) -> object:
    if isinstance(value, str):
        word = value.strip().lower()
        return DIET_WORDS.get(word, word)
    return value


def _clean_city(value: str) -> str:
    for city in CITY_CENTRES:
        if city.lower() == value.strip().lower():
            return city
    raise ValueError(f"City must be one of: {', '.join(sorted(CITY_CENTRES))}")


DietIn = Annotated[Diet, BeforeValidator(_clean_diet)]
CityIn = Annotated[str, AfterValidator(_clean_city)]
AllergensIn = Annotated[list[str], AfterValidator(lambda v: sorted(normalize_allergens(v)))]
BudgetIn = Annotated[int, Field(gt=0, le=100_000)]
AddressIn = Annotated[str, Field(min_length=3, max_length=300)]


class EvalProfile(BaseModel):
    diet: DietIn
    allergens: AllergensIn = []
    city: CityIn
    budget: BudgetIn | None = None


class SignUp(EvalProfile):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    address: AddressIn


class Login(BaseModel):
    email: EmailStr
    password: str = Field(max_length=128)


class ProfileUpdate(EvalProfile):
    """The whole profile is sent each time, so nothing changes by accident."""
    address: AddressIn


class ProfileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    email: str | None
    address: str
    city: str
    diet: Diet
    allergens: list[str]
    budget: int | None


class TokenOut(BaseModel):
    token: str