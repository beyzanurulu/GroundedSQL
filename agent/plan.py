"""LLM'in "anla" adımında ürettiği yapılandırılmış plan.

LLM SQL yazmaz; sadece bu şemayı doldurur. Derleyici (compiler.py) planı
metrics.yml'ye göre doğrular ve SQL'e çevirir.
"""
from typing import Literal

from pydantic import BaseModel, Field

FilterOp = Literal["=", "!=", "in", "not in", ">", ">=", "<", "<="]


class Filter(BaseModel):
    dimension: str = Field(description="Filtrelenen boyutun adı (dimensions ya da time_dimensions'tan).")
    op: FilterOp = Field(description="Karşılaştırma. Birden fazla değer için 'in' / 'not in'.")
    values: list[str] = Field(description="Değerler, metin olarak (ör. ['SP'], ['2017'], ['true']).")


class OrderBy(BaseModel):
    field: str = Field(description="Sıralanacak metrik ya da boyut adı.")
    direction: Literal["asc", "desc"] = "desc"


class QueryPlan(BaseModel):
    action: Literal["answer", "clarify", "reject"] = Field(
        description="answer: metriklerle cevaplanabilir. clarify: soru belirsiz, kullanıcıya sor. "
        "reject: tanımlı metriklerle cevaplanamaz ya da iki veri setini birleştiriyor."
    )
    metrics: list[str] = Field(default_factory=list, description="Metrik adları (aynı domain'den, en fazla 3).")
    dimensions: list[str] = Field(default_factory=list, description="Kırılım boyutları (en fazla 2).")
    filters: list[Filter] = Field(default_factory=list)
    date_from: str | None = Field(default=None, description="Başlangıç tarihi, YYYY-MM-DD (dahil).")
    date_to: str | None = Field(default=None, description="Bitiş tarihi, YYYY-MM-DD (dahil).")
    order_by: OrderBy | None = None
    limit: int | None = Field(default=None, description="'En yüksek 5' gibi sorularda satır sayısı.")
    clarification: str | None = Field(default=None, description="action=clarify ise kullanıcıya sorulacak soru.")
    reject_reason: Literal["undefined_metric", "cross_domain", "out_of_scope"] | None = None
    message: str | None = Field(default=None, description="action=reject ise kısa açıklama.")
