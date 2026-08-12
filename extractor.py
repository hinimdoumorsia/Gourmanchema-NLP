import os
from PyPDF2 import PdfReader, PdfWriter

def diviser_pdf_en_sous_pdfs(fichier_pdf_entree, dossier_sortie="Dictionnaire-Gurmancema-francais", max_pages=2):
    """
    Divise un fichier PDF en plusieurs sous-PDFs contenant au maximum 'max_pages' pages.
    """
    
    # Créer le dossier de sortie s'il n'existe pas
    if not os.path.exists(dossier_sortie):
        os.makedirs(dossier_sortie)
        print(f"Dossier '{dossier_sortie}' créé avec succès.")
    
    try:
        # Lire le PDF d'entrée
        with open(fichier_pdf_entree, 'rb') as fichier:
            lecteur = PdfReader(fichier)
            nombre_total_pages = len(lecteur.pages)
            
            if nombre_total_pages == 0:
                print("Le PDF est vide.")
                return
            
            print(f"Nombre total de pages : {nombre_total_pages}")
            
            # Calculer le nombre de sous-PDFs nécessaires
            nombre_sous_pdfs = (nombre_total_pages + max_pages - 1) // max_pages
            
            # Diviser le PDF
            for i in range(nombre_sous_pdfs):
                ecrivain = PdfWriter()
                page_debut = i * max_pages
                page_fin = min((i + 1) * max_pages, nombre_total_pages)
                
                for j in range(page_debut, page_fin):
                    ecrivain.add_page(lecteur.pages[j])
                
                nom_fichier_sortie = f"partie_{i+1:03d}.pdf"
                chemin_complet = os.path.join(dossier_sortie, nom_fichier_sortie)
                
                with open(chemin_complet, 'wb') as fichier_sortie:
                    ecrivain.write(fichier_sortie)
                
                print(f"Sous-PDF créé : {nom_fichier_sortie} (pages {page_debut+1} à {page_fin})")
            
            print(f"\n✅ Division terminée ! {nombre_sous_pdfs} sous-PDFs créés dans le dossier '{dossier_sortie}'")
            
    except FileNotFoundError:
        print(f"❌ Erreur : Le fichier '{fichier_pdf_entree}' n'a pas été trouvé.")
    except Exception as e:
        print(f"❌ Une erreur est survenue : {e}")

if __name__ == "__main__":
    # Remplacez 'votre_fichier.pdf' par le nom de votre fichier PDF
    fichier_source = "606236872-Dictionnaire-Gurmancema-francais.pdf"  # À MODIFIER !
    
    # Appeler la fonction
    diviser_pdf_en_sous_pdfs(fichier_source)