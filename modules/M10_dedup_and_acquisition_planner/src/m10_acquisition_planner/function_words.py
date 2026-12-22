FOREIGN_FUNCTION_WORDS: frozenset[str] = frozenset(
    (
        *("para", "como", "sobre", "entre", "pela", "pelo", "pelas", "pelos", "quando", "onde"),
        *("numa", "seus", "suas", "mais", "esta", "este", "essa", "esse", "isso", "também"),
        *("desde", "hasta", "según", "cuando", "donde", "pero", "unos", "unas", "sino", "cómo"),
        *("dans", "pour", "avec", "sans", "sous", "leur", "leurs", "cette", "comme", "entre"),
        *("della", "delle", "degli", "dello", "dalla", "dalle", "nella", "nelle", "negli"),
        *("sulla", "sulle", "sugli", "alla", "alle", "agli", "come", "sono", "questo", "questa"),
        *("eine", "einer", "eines", "einem", "einen", "oder", "über", "unter", "nach", "durch"),
        *("beim", "wird", "werden", "sind", "sich", "nicht", "auch", "zwischen", "ohne", "gegen"),
        *("voor", "naar", "door", "deze", "niet", "over", "onder", "tussen", "tegen", "zijn"),
        *("wordt", "worden", "maar", "zonder", "jest", "przez", "oraz", "przy", "które", "który"),
        *("için", "gibi", "veya", "daha", "olan", "olarak", "kadar", "göre", "bile"),
        *("чтобы", "если", "также", "между", "через", "после", "який", "яка", "щодо"),
        *("στην", "στον", "στις", "τους", "είναι", "αυτό", "αυτή", "μεταξύ", "όπως"),
        *("في", "من", "على", "إلى", "عن", "مع", "هذا", "هذه", "التي", "الذي", "أو", "ما", "أن"),
        *("में", "के", "की", "का", "से", "और", "को", "पर", "है", "हैं", "एक", "लिए", "ने"),
        *("کے", "کی", "کا", "میں", "اور", "سے", "کو", "پر", "ہے", "การ", "และ", "àwọn"),
    )
)
