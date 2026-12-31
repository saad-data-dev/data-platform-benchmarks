J’ai comparé un CSV et trois variantes Parquet sur les mêmes 100 000 lignes de commande synthétiques avec PyArrow.

Parquet avec Zstandard occupe 458 635 octets, soit environ 21 % de la taille du CSV. En lecture complète, sa latence médiane est de 3,01 ms, contre 16,44 ms pour le CSV. Parquet sans compression obtient la médiane la plus basse, à 2,47 ms, et produit le fichier le plus volumineux.

Les résultats ont été vérifiés pour chacun des 240 échantillons. Ces mesures décrivent un jeu de données entier, un hôte Linux et des lectures à cache chaud. L’étude de cas inclut les mesures brutes et les commandes de reproduction.

#DataEngineering #ApacheParquet #PyArrow #Benchmarking
