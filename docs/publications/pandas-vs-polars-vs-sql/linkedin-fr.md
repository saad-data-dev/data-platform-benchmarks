J’ai comparé Pandas, Polars et PostgreSQL SQL sur les mêmes 100 000 lignes de commande synthétiques. Les trois approches ont renvoyé les mêmes résultats ordonnés pour quatre transformations, et les 240 mesures ont réussi.

Sur la jointure suivie d’une agrégation, les latences médianes côté client sont de 53,69 ms pour Pandas, 13,59 ms pour Polars et 61,45 ms pour PostgreSQL. La mesure commence avec les données préparées et se termine quand le résultat est disponible en tuples Python. Elle inclut le transfert SQL et le décodage, tandis que la préparation initiale figure séparément dans le rapport.

L’étude de cas contient les mesures brutes, la validation des résultats et les instructions de reproduction.

#DataEngineering #Pandas #Polars #PostgreSQL
