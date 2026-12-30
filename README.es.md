# Encore

Encore es un gestor de portapapeles para GNOME en Wayland. Mantiene un historial
del contenido copiado, permite buscar en él y se maneja principalmente con el
teclado. Sus funciones toman como referencia [Ditto](https://ditto-cp.sourceforge.io/)
para Windows.

[English version](README.md)

## Estado

Encore se encuentra en una fase inicial de desarrollo (versión 0.1). El servicio
de historial, el cliente de línea de comandos, la captura del portapapeles y la
ventana emergente son funcionales. Consulte la
[hoja de ruta](docs/ROADMAP.md), disponible en inglés.

## Uso

Pulse Ctrl+Shift+V para abrir la ventana emergente. Escriba para filtrar el
historial.

| Tecla | Acción |
|---|---|
| Flechas, Re Pág, Av Pág | Seleccionar un elemento |
| Intro, o un clic | Pegar el elemento seleccionado |
| Ctrl+1 a Ctrl+9 | Pegar el elemento con ese número |
| Mayús+Intro | Pegar como texto sin formato |
| F3 | Mostrar u ocultar el panel de vista previa |
| Ctrl+P | Fijar o soltar el elemento seleccionado |
| Mayús+Supr | Eliminar el elemento seleccionado |
| Ctrl+, | Abrir las preferencias |
| Esc | Cerrar la ventana |

Los elementos se pegan con Mayús+Insert. Por ahora, los elementos HTML se pegan
como texto. En las terminales, donde Ctrl+Shift+V es el atajo habitual para
pegar, Mayús+Insert también pega.

El panel de vista previa muestra el texto completo del elemento seleccionado,
la imagen a mayor tamaño o las rutas de los archivos copiados. Se abre con F3 o
con el botón junto al campo de búsqueda, y permanece abierto la próxima vez que
se muestre la ventana.

Las preferencias, que se abren con el botón junto al campo de búsqueda, con
Ctrl+, o con `encore preferences`, permiten configurar el atajo de teclado, los
límites del historial y las aplicaciones cuyo contenido copiado no se guarda.

## Desarrollo

Requisitos: Python 3.11 o posterior, PyGObject, GTK 4, libadwaita 1.5 o
posterior, GdkPixbuf y SQLite 3.34 o posterior con FTS5. En Ubuntu:

```bash
sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 gir1.2-gdkpixbuf-2.0
```

Ejecución desde el código fuente:

```bash
export PYTHONPATH=src
python3 -m encore daemon &
echo "ejemplo" | python3 -m encore add
python3 -m encore list
python3 -m encore search ejem
```

Instalación de una versión de desarrollo para el usuario actual (lanzador del
comando, activación por D-Bus y extensión de GNOME Shell). Es necesario iniciar
una nueva sesión para cargar la extensión:

```bash
tools/dev-install.sh
tools/dev-install.sh uninstall
```

Ejecución de las pruebas (las de la extensión requieren `gjs`):

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

## Licencia

Encore es software libre distribuido bajo la
[Licencia Pública General de GNU, versión 3 o posterior](LICENSE).
