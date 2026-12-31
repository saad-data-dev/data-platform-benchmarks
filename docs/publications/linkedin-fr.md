J’ai créé Data Platform Benchmarks pour comparer des charges analytiques avec des données reproductibles, des résultats SQL validés et un périmètre de mesure explicite.

Ma première expérience PostgreSQL vs ClickHouse porte sur 15 requêtes et des données e-commerce synthétiques. Les deux moteurs ont renvoyé les mêmes résultats à 10 000 et 100 000 lignes de commande.

À 10 000 lignes, PostgreSQL a affiché la latence médiane côté client la plus basse sur 12 scénarios sur 15. À 100 000 lignes, ClickHouse a affiché la plus basse sur 14 scénarios. Pour le regroupement à forte cardinalité, j’ai mesuré 53,74 ms sur PostgreSQL et 11,22 ms sur ClickHouse à 100 000 lignes.

Ces observations proviennent d’un hôte Linux partagé, avec trois répétitions par requête et par moteur et des ressources configurées différemment. Elles illustrent l’influence de la volumétrie et de la forme des requêtes sur la comparaison.

L’étude de cas contient les mesures individuelles, les vérifications SQL et les étapes de reproduction. Vos retours m’intéressent sur la manière dont vous isolez le coût du pilote dans vos benchmarks analytiques.

#DataEngineering #PostgreSQL #ClickHouse #Benchmarking
