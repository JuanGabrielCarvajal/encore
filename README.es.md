# Encore

Encore es un gestor de portapapeles para GNOME en Wayland. Mantiene un historial
del contenido copiado, permite buscar en él y se maneja principalmente con el
teclado. Sus funciones toman como referencia [Ditto](https://ditto-cp.sourceforge.io/)
para Windows.

[English version](README.md)

## Estado

Encore se encuentra en una fase inicial de desarrollo (versión 0.1). El servicio
de historial y el cliente de línea de comandos son funcionales. La extensión de
GNOME Shell y la ventana emergente están en desarrollo. Consulte la
[hoja de ruta](docs/ROADMAP.md), disponible en inglés.

## Desarrollo

Requisitos: Python 3.11 o posterior, PyGObject y SQLite 3.34 o posterior con
FTS5. En Ubuntu:

```bash
sudo apt install python3-gi
```

Ejecución desde el código fuente:

```bash
export PYTHONPATH=src
python3 -m encore daemon &
echo "ejemplo" | python3 -m encore add
python3 -m encore list
python3 -m encore search ejem
```

Ejecución de las pruebas:

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

## Licencia

Encore es software libre distribuido bajo la
[Licencia Pública General de GNU, versión 3 o posterior](LICENSE).
