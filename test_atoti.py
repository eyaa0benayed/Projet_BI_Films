import atoti as tt
import pandas as pd

df = pd.DataFrame({
    "film_id": [1, 2, 3],
    "annee": ["2000", "2000", "2001"],
    "recettes": [10.0, 20.0, 30.0],
})

with tt.Session.start() as session:
    table = session.read_pandas(df, table_name="films", keys={"film_id"})
    cube = session.create_cube(table, mode="manual")
    cube.hierarchies["Annee"] = [table["annee"]]
    cube.measures["Recettes"] = tt.agg.sum(table["recettes"])
    print(cube.query(cube.measures["Recettes"], levels=[cube.levels["annee"]]))
    print("TEST ATOTI REUSSI")
