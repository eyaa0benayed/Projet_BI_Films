import pandas as pd
from sklearn.linear_model import LinearRegression
from sklearn.model_selection import train_test_split
from sklearn.metrics import mean_squared_error, r2_score

def entrainer_modele(df):
    """Entraîne un modèle pour prévoir les recettes en fonction du budget."""
    donnees = df.dropna(subset=["budget_usd", "recettes_usd"]).copy()
    
    X = donnees[["budget_usd"]]
    y = donnees["recettes_usd"]
    
    X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=42)
    
    modele = LinearRegression()
    modele.fit(X_train, y_train)
    
    predictions = modele.predict(X_test)
    
    mse = mean_squared_error(y_test, predictions)
    r2 = r2_score(y_test, predictions)
    
    # On appelle bien la variable "resultats" avec un S
    resultats = pd.DataFrame({
        "Budget": X_test["budget_usd"],
        "Recettes réelles": y_test,
        "Recettes prévues": predictions
    })
    
    return modele, resultats, mse, r2, donnees