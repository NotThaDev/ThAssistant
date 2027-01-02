"""Tells if a text can be Italian. Parakeet guesses the language of each sentence, and with a weak voice it often writes
an English one: "Ferma il timer" became "Fair made time"."""
import re

# One of these is enough. No word that is also common in English, Spanish or Portuguese ("come", "a", "la", "no").
_ITALIAN = frozenset("""
il lo gli uno una un' di del dello della dei degli delle dal dalla dallo dai dagli alla allo ai agli alle nel nello nella
nei negli nelle sul sullo sulla sui sulle su col tra fra e ed è o oppure ma però che chi cui cosa cos' quando quanto quanta
quanti quante dove dov' perché quale quali qual com' quindi allora anche ancora già mai sempre poi prima dopo adesso ora oggi
domani ieri stasera stamattina stanotte dopodomani sì non nessuno niente nulla tutto tutti tutte ogni molto molti poco
po' più meno troppo bene io tu lui lei noi voi mi ti ci vi si ne mio mia miei tuo tua suo sua nostro questo questa
questi queste quello quella quelli sono sei siamo siete sia ero era erano sarà sarai ho hai ha abbiamo avete hanno avevo
aveva avrà fa fai faccio fare fatto facciamo farà posso puoi può possiamo potremmo potresti devo devi deve dovrei voglio
vuoi vuole vorrei so sai sa vado vai va andiamo andare sto stai sta stanno dimmi dammi dici dice dire detto fammi metti
mettere imposta impostare togli mostra mostrami apri chiudi alza abbassa aumenta ferma fermati annulla spegni accendi
cerca trova leggi scrivi racconta raccontami consigliami spiegami ricordami aiutami ascolta senti salta riproduci suona
grazie prego ciao buongiorno buonasera buonanotte scusa favore ore minuti minuto secondi ore giorno giorni settimana mese
anno anni tempo pioggia piove sole gradi due tre quattro cinque sette otto nove dieci venti trenta quaranta cinquanta
sessanta cento mille luminosità schermo scheda batteria
""".split())

# Only if no Italian word is there: one of these is enough to say that it is not.
_FOREIGN = frozenset("""
the an and or but of to from for with without at by on off into over this that these those there here it its it's is are
was were be been being am i'm you your you're he she we we're they them their his her my mine our us who what what's when
where why which how do does did done don't doesn't didn't can can't could will would won't shall should must may might
have has had haven't get got go going gone make made makes take took give gave want wanna like just not yes yeah yep nope
okay uh um oh hey hi hello bye well very really some any all more most than then so if because as out up down about again
now today tomorrow time song thing things way one two three four five six seven eight nine ten good bad new old big right
left back day days night week year man people let let's see say said tell know think look need feel thank thanks please
sorry anyway anyways off turn set
que qué está esta es el los las por para yo tú usted pero muy como cómo um uma ele ela eu você não sim isso com mais
je tu es est merci nossa feliz les des une pas pour avec vous nous et où oui c'est und der die das ist ich nicht ein eine mit auf wir sie
""".split()) - _ITALIAN

_WORDS = re.compile(r"[^\W\d_]+'?[^\W\d_]*|\d+")


def possible(text: str) -> bool:
    """False only with a reason: a name, a title or a doubt is accepted."""
    words = _WORDS.findall(text.lower().replace("’", "'"))
    parts = set(words)
    for word in words:  # "dov'è" is also "dov'" and "è"
        before, mark, after = word.partition("'")
        parts |= {before + mark, after}
    if parts & _ITALIAN:
        return True
    if parts & _FOREIGN:
        return False
    # Other alphabets, or a few unknown words that do not end like Italian ones.
    return all(word[0].isdigit() or word[-1] in "aeiouàèéìòù" for word in words) or len(words) == 1 and text.isascii()
