from sklearn.pipeline import Pipeline
from sklearn.compose import ColumnTransformer
from sklearn.preprocessing import StandardScaler, OrdinalEncoder, OneHotEncoder
from sklearn.impute import SimpleImputer


def build_preprocessor(num_features, bool_features, cat_ordinal, cat_ohe):
    """Les scalers/encodeurs sont fittés sur X_train uniquement (anti-leakage)."""
    condition_order = [["Clear", "Cloudy", "Rainy", "Foggy", "Snowy", "Stormy"]]

    num_pipe = Pipeline(
        [
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", StandardScaler()),
        ]
    )
    bool_pipe = Pipeline(
        [
            ("imputer", SimpleImputer(strategy="most_frequent")),
        ]
    )
    ordinal_pipe = Pipeline(
        [
            ("imputer", SimpleImputer(strategy="most_frequent")),
            (
                "encoder",
                OrdinalEncoder(
                    categories=condition_order, handle_unknown="use_encoded_value", unknown_value=-1
                ),
            ),
        ]
    )
    ohe_pipe = Pipeline(
        [
            ("imputer", SimpleImputer(strategy="most_frequent")),
            (
                "encoder",
                OneHotEncoder(sparse_output=False, handle_unknown="ignore", max_categories=30),
            ),
        ]
    )

    transformers = [
        ("num", num_pipe, num_features),
        ("bool", bool_pipe, bool_features),
    ]
    if cat_ordinal:
        transformers.append(("ordinal", ordinal_pipe, cat_ordinal))
    if cat_ohe:
        transformers.append(("ohe", ohe_pipe, cat_ohe))

    return ColumnTransformer(transformers, remainder="drop")
