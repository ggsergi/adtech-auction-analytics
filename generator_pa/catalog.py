"""Reference data: Spanish provinces and the vehicle model catalogue.

Province codes follow the INE numbering. Population figures are rounded,
approximate values (thousands) used only as sampling weights, not as facts.
Car makes and models are real market names; every price is a synthetic reference.
"""

import pandas as pd

# (province_id, province_name, region, approx_population_thousands, timezone)
PROVINCES = [
    ("01", "Araba/Álava", "País Vasco", 335), ("02", "Albacete", "Castilla-La Mancha", 385),
    ("03", "Alicante", "Comunitat Valenciana", 1950), ("04", "Almería", "Andalucía", 740),
    ("05", "Ávila", "Castilla y León", 160), ("06", "Badajoz", "Extremadura", 670),
    ("07", "Illes Balears", "Illes Balears", 1180), ("08", "Barcelona", "Cataluña", 5700),
    ("09", "Burgos", "Castilla y León", 360), ("10", "Cáceres", "Extremadura", 390),
    ("11", "Cádiz", "Andalucía", 1250), ("12", "Castellón", "Comunitat Valenciana", 600),
    ("13", "Ciudad Real", "Castilla-La Mancha", 490), ("14", "Córdoba", "Andalucía", 775),
    ("15", "A Coruña", "Galicia", 1120), ("16", "Cuenca", "Castilla-La Mancha", 195),
    ("17", "Girona", "Cataluña", 790), ("18", "Granada", "Andalucía", 925),
    ("19", "Guadalajara", "Castilla-La Mancha", 270), ("20", "Gipuzkoa", "País Vasco", 725),
    ("21", "Huelva", "Andalucía", 525), ("22", "Huesca", "Aragón", 225),
    ("23", "Jaén", "Andalucía", 625), ("24", "León", "Castilla y León", 450),
    ("25", "Lleida", "Cataluña", 445), ("26", "La Rioja", "La Rioja", 320),
    ("27", "Lugo", "Galicia", 325), ("28", "Madrid", "Comunidad de Madrid", 6900),
    ("29", "Málaga", "Andalucía", 1720), ("30", "Murcia", "Región de Murcia", 1550),
    ("31", "Navarra", "Comunidad Foral de Navarra", 670), ("32", "Ourense", "Galicia", 305),
    ("33", "Asturias", "Principado de Asturias", 1010), ("34", "Palencia", "Castilla y León", 160),
    ("35", "Las Palmas", "Canarias", 1130), ("36", "Pontevedra", "Galicia", 945),
    ("37", "Salamanca", "Castilla y León", 330), ("38", "Santa Cruz de Tenerife", "Canarias", 1050),
    ("39", "Cantabria", "Cantabria", 590), ("40", "Segovia", "Castilla y León", 155),
    ("41", "Sevilla", "Andalucía", 1950), ("42", "Soria", "Castilla y León", 90),
    ("43", "Tarragona", "Cataluña", 830), ("44", "Teruel", "Aragón", 135),
    ("45", "Toledo", "Castilla-La Mancha", 715), ("46", "Valencia", "Comunitat Valenciana", 2650),
    ("47", "Valladolid", "Castilla y León", 520), ("48", "Bizkaia", "País Vasco", 1150),
    ("49", "Zamora", "Castilla y León", 170), ("50", "Zaragoza", "Aragón", 975),
    ("51", "Ceuta", "Ceuta", 83), ("52", "Melilla", "Melilla", 85),
]
CANARY_PROVINCES = {"35", "38"}

# (make, model, segment, body_type, ref_new_price_eur, popularity, powertrain)
# powertrain: ice (petrol/diesel mix), hybrid, electric
MODELS = [
    ("SEAT", "Ibiza", "utilitario", "hatchback", 18000, 9, "ice"),
    ("SEAT", "León", "compacto", "hatchback", 24000, 9, "ice"),
    ("SEAT", "Arona", "suv", "suv", 22000, 7, "ice"),
    ("SEAT", "Ateca", "suv", "suv", 29000, 6, "ice"),
    ("SEAT", "Tarraco", "suv", "suv", 36000, 3, "ice"),
    ("CUPRA", "Formentor", "suv", "suv", 38000, 4, "ice"),
    ("CUPRA", "Born", "compacto", "hatchback", 40000, 2, "electric"),
    ("Volkswagen", "Polo", "utilitario", "hatchback", 20000, 7, "ice"),
    ("Volkswagen", "Golf", "compacto", "hatchback", 28000, 9, "ice"),
    ("Volkswagen", "T-Roc", "suv", "suv", 29000, 7, "ice"),
    ("Volkswagen", "Tiguan", "suv", "suv", 36000, 6, "ice"),
    ("Volkswagen", "Passat", "berlina", "sedan", 38000, 3, "ice"),
    ("Volkswagen", "Touran", "monovolumen", "mpv", 32000, 2, "ice"),
    ("Volkswagen", "Caddy", "comercial", "van", 27000, 3, "ice"),
    ("Renault", "Clio", "utilitario", "hatchback", 18000, 8, "ice"),
    ("Renault", "Mégane", "compacto", "hatchback", 25000, 6, "ice"),
    ("Renault", "Captur", "suv", "suv", 23000, 7, "ice"),
    ("Renault", "Austral", "suv", "suv", 34000, 3, "hybrid"),
    ("Renault", "Kangoo", "comercial", "van", 24000, 3, "ice"),
    ("Dacia", "Sandero", "utilitario", "hatchback", 14000, 7, "ice"),
    ("Dacia", "Duster", "suv", "suv", 19000, 7, "ice"),
    ("Dacia", "Jogger", "monovolumen", "mpv", 20000, 2, "ice"),
    ("Peugeot", "208", "utilitario", "hatchback", 20000, 8, "ice"),
    ("Peugeot", "308", "compacto", "hatchback", 27000, 6, "ice"),
    ("Peugeot", "2008", "suv", "suv", 25000, 7, "ice"),
    ("Peugeot", "3008", "suv", "suv", 34000, 6, "ice"),
    ("Peugeot", "5008", "suv", "suv", 38000, 3, "ice"),
    ("Peugeot", "Partner", "comercial", "van", 25000, 2, "ice"),
    ("Citroën", "C3", "utilitario", "hatchback", 18000, 6, "ice"),
    ("Citroën", "C4", "compacto", "hatchback", 25000, 4, "ice"),
    ("Citroën", "C5 Aircross", "suv", "suv", 32000, 3, "ice"),
    ("Citroën", "Berlingo", "comercial", "van", 24000, 4, "ice"),
    ("Opel", "Corsa", "utilitario", "hatchback", 19000, 7, "ice"),
    ("Opel", "Astra", "compacto", "hatchback", 26000, 6, "ice"),
    ("Opel", "Mokka", "suv", "suv", 25000, 3, "ice"),
    ("Opel", "Grandland", "suv", "suv", 32000, 3, "ice"),
    ("Ford", "Fiesta", "utilitario", "hatchback", 18000, 6, "ice"),
    ("Ford", "Focus", "compacto", "hatchback", 25000, 7, "ice"),
    ("Ford", "Puma", "suv", "suv", 25000, 5, "ice"),
    ("Ford", "Kuga", "suv", "suv", 34000, 5, "hybrid"),
    ("Ford", "Transit Custom", "comercial", "van", 38000, 2, "ice"),
    ("Toyota", "Yaris", "utilitario", "hatchback", 21000, 7, "hybrid"),
    ("Toyota", "Corolla", "compacto", "hatchback", 28000, 7, "hybrid"),
    ("Toyota", "C-HR", "suv", "suv", 31000, 6, "hybrid"),
    ("Toyota", "RAV4", "suv", "suv", 39000, 5, "hybrid"),
    ("Hyundai", "i20", "utilitario", "hatchback", 18000, 4, "ice"),
    ("Hyundai", "i30", "compacto", "hatchback", 24000, 4, "ice"),
    ("Hyundai", "Kona", "suv", "suv", 26000, 5, "hybrid"),
    ("Hyundai", "Tucson", "suv", "suv", 33000, 6, "hybrid"),
    ("Kia", "Picanto", "utilitario", "hatchback", 13000, 3, "ice"),
    ("Kia", "Ceed", "compacto", "hatchback", 24000, 4, "ice"),
    ("Kia", "Niro", "suv", "suv", 31000, 4, "hybrid"),
    ("Kia", "Sportage", "suv", "suv", 33000, 6, "hybrid"),
    ("Nissan", "Micra", "utilitario", "hatchback", 16000, 3, "ice"),
    ("Nissan", "Juke", "suv", "suv", 23000, 4, "ice"),
    ("Nissan", "Qashqai", "suv", "suv", 31000, 7, "ice"),
    ("Nissan", "Leaf", "compacto", "hatchback", 32000, 2, "electric"),
    ("BMW", "Serie 1", "compacto", "hatchback", 33000, 5, "ice"),
    ("BMW", "Serie 3", "berlina", "sedan", 45000, 6, "ice"),
    ("BMW", "Serie 5", "berlina", "sedan", 60000, 3, "ice"),
    ("BMW", "X1", "suv", "suv", 44000, 4, "ice"),
    ("BMW", "X3", "suv", "suv", 55000, 3, "ice"),
    ("Mercedes-Benz", "Clase A", "compacto", "hatchback", 35000, 5, "ice"),
    ("Mercedes-Benz", "Clase C", "berlina", "sedan", 48000, 5, "ice"),
    ("Mercedes-Benz", "Clase E", "berlina", "sedan", 62000, 3, "ice"),
    ("Mercedes-Benz", "GLA", "suv", "suv", 44000, 3, "ice"),
    ("Mercedes-Benz", "GLC", "suv", "suv", 58000, 3, "ice"),
    ("Audi", "A3", "compacto", "hatchback", 34000, 6, "ice"),
    ("Audi", "A4", "berlina", "sedan", 44000, 5, "ice"),
    ("Audi", "Q3", "suv", "suv", 42000, 4, "ice"),
    ("Audi", "Q5", "suv", "suv", 55000, 3, "ice"),
    ("Tesla", "Model 3", "berlina", "sedan", 42000, 3, "electric"),
    ("Tesla", "Model Y", "suv", "suv", 46000, 3, "electric"),
    ("Skoda", "Fabia", "utilitario", "hatchback", 18000, 3, "ice"),
    ("Skoda", "Octavia", "compacto", "hatchback", 27000, 5, "ice"),
    ("Skoda", "Kodiaq", "suv", "suv", 37000, 2, "ice"),
    ("Mazda", "Mazda3", "compacto", "hatchback", 26000, 2, "ice"),
    ("Mazda", "CX-5", "suv", "suv", 33000, 3, "ice"),
    ("Fiat", "500", "utilitario", "hatchback", 17000, 4, "ice"),
    ("Fiat", "Panda", "utilitario", "hatchback", 14000, 3, "ice"),
    ("MG", "ZS", "suv", "suv", 21000, 3, "ice"),
    ("Volvo", "XC40", "suv", "suv", 42000, 2, "ice"),
    ("Volvo", "XC60", "suv", "suv", 55000, 2, "hybrid"),
    ("Jeep", "Compass", "suv", "suv", 35000, 2, "ice"),
]
PREMIUM_MAKES = {"BMW", "Mercedes-Benz", "Audi", "Volvo", "Tesla"}


def locations_table():
    df = pd.DataFrame(PROVINCES, columns=["province_id", "province_name", "region", "population_k"])
    df["timezone"] = df["province_id"].map(lambda p: "Atlantic/Canary" if p in CANARY_PROVINCES else "Europe/Madrid")
    df["population_weight"] = (df["population_k"] / df["population_k"].sum()).round(6)
    return df.drop(columns="population_k")


def models_table():
    df = pd.DataFrame(MODELS, columns=["make", "model", "segment", "body_type",
                                       "ref_new_price_eur", "popularity", "powertrain"])
    df.insert(0, "model_id", [f"mdl_{i + 1:03d}" for i in range(len(df))])
    df["is_premium"] = df["make"].isin(PREMIUM_MAKES)
    return df
