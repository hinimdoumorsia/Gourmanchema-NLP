# Extraction et préparation de données lexicales Gourmanchema pour les LLM

## Présentation du projet

![Gourmanchema-NLP](image/gourmenthemaimage.png)

Le **Gourmanchéma (Gulmancema, ISO 639-3 : gux)** est une langue de la famille Niger-Congo, branche Gur, parlée principalement au Burkina Faso, au Niger, au Bénin et au Togo. Malgré son importance linguistique et culturelle, elle demeure très peu représentée dans les ressources numériques et les grands modèles de langage (Large Language Models — LLMs). Cette situation illustre les inégalités persistantes dans le développement des technologies d'intelligence artificielle pour les langues africaines à faibles ressources. À titre d'exemple, **NLLB-200**, le modèle multilingue de Meta, prend en charge 200 langues, dont 55 langues africaines, soit 27,5 % de son inventaire linguistique. Cependant, le Gourmanchéma ne figure pas dans sa liste officielle de langues prises en charge. D'autres modèles multilingues, comme **mT5**, **Aya Expanse** et les modèles de la famille **Qwen**, présentent également des niveaux de couverture linguistique variables. Des expérimentations récentes d'adaptation de Qwen3 au Mooré intègrent quelques ressources en Gulmancema, mais cela ne constitue pas encore une solution linguistique complète et spécifiquement développée pour cette langue.

**Gourmanchema-NLP** a pour ambition de contribuer à combler cette lacune en construisant un vaste corpus linguistique numérique, diversifié, structuré et de haute qualité pour le Gourmanchéma. Le projet repose sur la collecte de données provenant de sources multiples : dictionnaires, ouvrages, documents éducatifs, publications, textes culturels, transcriptions de conversations, ressources audiovisuelles et contributions de locuteurs natifs. Ces données seront progressivement extraites, nettoyées, normalisées, dédupliquées, annotées et validées avec la participation de locuteurs et de personnes maîtrisant la langue. L'objectif n'est pas uniquement de constituer une base de données lexicales, mais de développer un véritable écosystème de données permettant de couvrir différents usages, registres, contextes et expressions de la langue. À terme, ce corpus servira de fondation à l'entraînement, au continued pretraining et à l'adaptation par fine-tuning de grands modèles de langage existants, afin de développer des modèles capables de comprendre, générer, traduire et traiter efficacement le Gourmanchéma. Le projet vise ainsi à faire passer cette langue d'une faible représentation numérique à une présence réelle dans les technologies modernes d'intelligence artificielle.

## Objectifs scientifiques et techniques

- Construire un corpus Gourmanchéma de grande ampleur à partir de sources multiples et complémentaires.
- Développer des pipelines automatisés d'extraction, de nettoyage, de normalisation et de structuration des données.
- Impliquer des locuteurs natifs dans la vérification, l'annotation et la validation linguistique.
- Constituer des jeux de données adaptés à différentes tâches NLP : traduction, classification, génération et compréhension de texte.
- Étudier l'adaptation de modèles multilingues existants par continued pretraining et fine-tuning.
- Développer et évaluer des modèles de langage spécifiquement adaptés au Gourmanchéma.
- Mettre progressivement à disposition des ressources, des benchmarks et des modèles réutilisables pour la recherche et les applications d'IA.

**Vision à long terme :** construire une infrastructure linguistique et technologique durable permettant au Gourmanchéma de disposer de ses propres ressources numériques, corpus de référence et modèles d'intelligence artificielle.
