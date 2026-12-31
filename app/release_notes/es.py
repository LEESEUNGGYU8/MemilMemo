"""Novedades (español). Traducido de ``ko.py``. Formato: ver ``__init__.py``."""

TEXT = """
## 1.4.0
### Agentes de IA
- Si activas Configuración > Agente de IA, los agentes de IA pueden leer, crear y cambiar tus notas.
- Los agentes que ejecutan comandos se conectan con el comando memil, y las apps de IA compatibles con MCP, con la configuración de MCP.
- Puedes registrar automáticamente las instrucciones de MemilMemo en Claude Code, Codex y otros.
- Puedes guardar un archivo de extensión de Claude Desktop para conectar MemilMemo.
- Puedes definir qué se permite a los agentes de IA y escribir indicaciones de trabajo.
- Los cambios de un agente de IA aparecen marcados como «AI» en el historial.
- Puedes recibir un aviso cuando tu agente de IA cambie una nota.
### Comodidad
- «Tareas», en la ventana principal, reúne las tareas pendientes de varias notas para marcarlas en un solo lugar.
- Los archivos guardados en una nota también se pueden abrir en los demás PC (hasta 200 MB).
- Puedes activar «Siempre visible» en cada nota.
- Puedes eliminar todos los elementos marcados a la vez desde el menú Más de la nota.
- Puedes elegir si se avisa a los demás cuando creas o editas una nota.
- Si escribes una dirección de correo como vínculo, se abre un mensaje nuevo en tu app de correo.
### Cambios
- Las notas privadas solo aparecen en los PC que hayas permitido, aunque el nombre sea el mismo.
- Se reforzaron las comprobaciones de seguridad al abrir archivos y vínculos recibidos de otros PC.
- Las ventanas de confirmación y de aviso tienen ahora el mismo aspecto que las demás.
- El orden de «Listo» y «Cancelar» en los ajustes de los widgets coincide ahora con el de las demás ventanas.
### Correcciones
- Se corrigió que la app siguiera mostrándose conectada tras perder la conexión con el PC compartido por suspensión o por desconectar el cable de red.
- Se corrigió que pudieran perderse cambios al cerrar la app sin conexión justo después de guardar texto o añadir un widget.
- Se corrigió que pudiera perderse el texto escrito si otro PC cambiaba la carpeta o la visibilidad de la nota mientras se guardaba.
- Se corrigió que un widget quedara inutilizable si se perdía la conexión justo después de añadirlo.
- Se corrigió que una acción en un widget no se aplicara si se perdía la conexión justo después.
- Se corrigió que una nota siguiera apareciendo como en edición en los demás PC tras restaurar una versión anterior en el PC compartido.
- Se corrigió que la cuenta regresiva, el calendario y las fechas de la lista siguieran en el día anterior si cambiaba la fecha con la app abierta.
- Se corrigió que pudiera quedar el formato anterior cuando una nota con formato pasaba a texto sin formato en otro PC.
- Se corrigió que cambiara el espacio por encima y por debajo de un widget al editar la nota.
- Se corrigió la lentitud al mostrar y escribir en notas con textos largos sin espacios.
- Se corrigió que los textos largos de las tarjetas de aviso se cortaran por arriba y por abajo.
- Se corrigió que el botón «Adjuntar como» tapara el nombre de un archivo adjuntado como vínculo.
- Se corrigió un posible cierre de la app cuando otro PC borraba todo el texto de una nota que mostraba el botón «Adjuntar como».
- Se corrigió que algunas funciones pudieran fallar de vez en cuando mientras se compartían notas (solo en la versión de la Store).

## 1.3.0
### Vídeos, diapositivas y tablas
- Puedes agregar un vídeo a una nota y reproducirlo dentro de ella o a pantalla completa.
- Puedes pasar las páginas de los archivos de PowerPoint y PDF dentro de una nota o mostrarlos como presentación a pantalla completa (los archivos de PowerPoint se agregan desde un PC que tenga PowerPoint).
- Los vídeos y diapositivas que agregas también aparecen en los demás PC y se pueden guardar como archivo original (versión 1.3.0 o posterior).
- Un rango de celdas copiado de Excel se pega en la nota como tabla y conserva las celdas combinadas, la alineación y la negrita.
- Puedes cambiar la forma de adjuntar un archivo desde la barra superior de los vídeos y diapositivas o desde el menú contextual de un vínculo a un archivo.
### Comodidad
- Puedes buscar en el texto de una nota con Ctrl+F. Las notas abiertas desde los resultados de la lista muestran dónde aparece el término buscado.
- Se agregó 'Duplicar' al menú de las notas y al de la lista.
- Puedes ocultar todas las notas por ahora y volver a mostrarlas desde el menú de la bandeja o con un atajo.
- Al arrastrar una nota de la lista a una carpeta de la izquierda, la nota pasa a esa carpeta.
- Puedes ordenar la lista por fecha de edición, fecha de creación o título.
- Se agregó la búsqueda a la ventana Historial de cambios.
- Se agregaron 'Buscar notas' y 'Nota del Portapapeles' al menú contextual del icono de la barra de tareas (excepto en la versión de la Store).
- Se agregó 'Buscar actualizaciones' en Configuración > Acerca de. Ahora la aplicación también busca una versión nueva una vez al día mientras está abierta (excepto en la versión de la Store).
- Se agregó 'Valorar' en Configuración > Acerca de (solo en la versión de la Store).
### Protección de datos
- La primera vez que se abre la aplicación tras una actualización, se guarda una copia de los datos de tus notas y se comprueba que coincide con el original antes de aplicar la actualización.
- La copia automática ahora incluye los archivos de vídeo y las diapositivas de tus notas.
### Interfaz
- Las notas plegadas en iconos ahora tienen forma de hoja de notas.
- Se redujo el tamaño de la instalación de 180 MB a 126 MB.
- Los avisos de mención permanecen en pantalla hasta que los cierras.
- Al pasar el ratón por el icono de usuario de la barra superior se muestran tu nombre y si estás en línea.
- El control de transparencia del menú de las notas ahora es más estrecho.
- Al pulsar Esc en el cuadro de búsqueda de la ventana principal se borra el término buscado.
- En la vista de cuadrícula, las teclas de dirección llevan a la nota de arriba, abajo, izquierda o derecha.
- En los textos que se pueden seleccionar con el ratón, como las direcciones, 'Copiar' del menú contextual copia todo el texto si no hay nada seleccionado.
- Se corrigieron erratas y se unificó la redacción de la interfaz.
### Correcciones
- Se corrigió que no apareciera el aviso al mencionar, o volver a mencionar, a alguien en una nota.
- Se corrigió que los avisos mostraran '(nota vacía)' en lugar del título en las notas con la primera línea en blanco.
- Se corrigió que no se pudieran abrir la configuración ni el historial de cambios con la ventana principal estrecha.
- Se corrigió el parpadeo de las listas desplegables, que al abrirse dejaban ver lo que había detrás.
- Se corrigió que se abriera un menú en inglés al pulsar la tecla Menú en una nota o al hacer clic derecho en una vista previa, un cuadro numérico o una barra de desplazamiento.
- Se corrigió que el menú exterior siguiera abierto después de elegir una opción de un submenú.
- Se corrigió que los widgets no cambiaran de tamaño hasta detener el ratón al arrastrar para redimensionarlos.
- Se corrigió que no se guardara el cambio en la forma de adjuntar los archivos arrastrados desde el Explorador.
- Se corrigió que se perdiera la entrada seleccionada al actualizarse la lista del historial de cambios.
- Se corrigió el contorno azul que aparecía alrededor del icono de usuario de la barra superior.

## 1.2.0
### Idiomas
- Se agregaron las interfaces en chino simplificado, chino tradicional y español.
- Se agregaron al widget Calendario los festivos de China, Taiwán, Hong Kong, España y México. Un calendario nuevo usa automáticamente el país de la configuración regional de Windows.
- Ahora puedes crear un recordatorio directamente desde las fechas en chino y en español del texto de la nota.
- En las notas en inglés y en español también se reconocen las fechas que indican solo el día, sin el mes.
- Ahora también puedes copiar números de teléfono con código de país y los de los países del idioma de la interfaz.
### Búsqueda y orden
- Puedes usar * y ? como comodines en la búsqueda.
- Si escribes solo consonantes coreanas, se buscan títulos, carpetas, etiquetas y @nombres por sus consonantes iniciales (no el texto de las notas).
- Si escribes en coreano con el teclado en modo inglés y no hay resultados, la búsqueda se repite en hangul.
- Con la interfaz en chino, puedes buscar títulos, carpetas, etiquetas y @nombres por las iniciales de su pinyin.
- Las carpetas, etiquetas y nombres se ordenan alfabéticamente según el idioma de la interfaz, y los números de los nombres se comparan por su valor.
### Importar de Notas rápidas
- En Configuración > Importar puedes traer las notas de Notas rápidas de Windows con su formato, imágenes y posición.
- Los archivos de Notas rápidas de Windows 7 y 8 también aparecen automáticamente en la lista.
- Al activar 'Buscar también notas eliminadas (beta)' se recuperan también las notas eliminadas en Notas rápidas que siguen en su archivo.
### Interfaz
- Se agregó 'Novedades' en Configuración > Acerca de.
- La línea de estado de la parte inferior de la ventana principal ahora aparece sobre la lista en lugar de empujarla hacia arriba.
- Se reorganizó la configuración: 'Mostrar animaciones' y 'Velocidad de animación' pasaron a General, y 'Minijuegos en las notas', a Notas.
- Se unificó el aspecto de las barras de desplazamiento, las listas y las casillas, que antes variaba entre ventanas.
- Los textos de la interfaz son ahora más breves y coherentes.
### Correcciones
- Se corrigió el recorte de la parte superior de la insignia de campana en los iconos de notas con recordatorio.
- Se corrigió el recorte de los nombres largos en la lista para agregar widgets.

## 1.1.0
### Ventana principal
- Se rediseñó la ventana principal. En la barra lateral puedes ver todas las notas o solo las visibles, las ocultas, las que tienen recordatorio y las de cada carpeta o etiqueta, y mostrarlas en lista o cuadrícula con tres tamaños.
- Al hacer clic en una nota de la lista, pasa al frente, y con otro clic vuelve a su estado anterior.
- Se adaptó la barra superior de todas las ventanas al diseño de la aplicación.
### Recordatorios
- Se agregaron los recordatorios de notas. Admiten repetición y aviso previo, y puedes indicar si los reciben todos, solo tú o los participantes que selecciones.
- Se agregó 'Programar desmarcado', que quita la marca de todas las tareas a intervalos fijos.
### Uso compartido
- Las notas convertidas en anuncio quedan fijadas al principio de la lista, y puedes ver quién las leyó.
- Si escribes @nombre en una nota, esa persona recibe una notificación.
### Escritura de notas
- Se agregaron los widgets Encuesta, Lista de pedidos, Escalera de la suerte, Cuenta regresiva, Calendario, Gráfico y Gomoku, además de las tablas.
- Puedes crear un recordatorio directamente desde una fecha del texto y copiar números de teléfono y direcciones de correo, mientras que las #etiquetas se reúnen en la barra lateral.
- Al seleccionar números se muestran la suma y el promedio, y al presionar Tab en una línea que termina en '=' se escribe el resultado.
- Puedes elegir de qué forma se agrega un archivo a una nota.
- Puedes definir la transparencia y el ajuste de línea de cada nota, y reducirla a un tamaño más pequeño. Al hacer doble clic en el controlador de tamaño, la altura se adapta al contenido.
### Funciones prácticas
- Se agregaron atajos globales y una ventana de búsqueda. Ctrl+Alt+N crea una nota nueva y Ctrl+Alt+F abre la búsqueda, y también puedes asignar botones del mouse.
- Puedes crear una nota nueva con el texto o la imagen del Portapapeles, una opción que también está en el menú contextual del escritorio y de los archivos.
- Se agregaron la impresión de notas, el guardado como PDF y la vista previa de impresión.
- Como función experimental, puedes anclar una nota a la ventana de un programa para que se mueva junto con ella.
### Rendimiento y correcciones
- Se redujo el uso de memoria, y la lista y la búsqueda son más rápidas incluso con muchas notas.
- Se corrigió el arrastre de texto dentro de una nota para que quede donde sueltas el mouse.
- Si el PC compartido tiene la versión 1.0.4 o anterior, no se pueden usar los recordatorios compartidos, los anuncios, las confirmaciones de lectura, las menciones con @nombre ni los widgets.

## 1.0.4
- Si eliges 'Usar solo en este PC' al iniciar la aplicación por primera vez, las notas se guardan únicamente en este PC y no se comparten con otros.
- Si usas la aplicación por tu cuenta y haces clic en 'Empezar a compartir' en Configuración > Red, este PC pasa a ser el PC compartido.
- Se agregó 'Cambiar conexión' en Configuración > Red.
- Ahora puedes organizar las listas en varios niveles. Tab mueve la línea un nivel hacia dentro y Shift+Tab, un nivel hacia fuera.
- En las listas con viñetas cuadradas, el símbolo cambia según el nivel en el orden ■ ○ – ·.
- Se agregaron las listas numeradas, que se renumeran cuando se insertan o eliminan líneas en medio.
- Si escribes -, 1. o [] al principio de una línea y luego un espacio, la línea se convierte en lista, y si presionas Backspace justo después, recuperas los caracteres originales.
- Las direcciones web y file: se convierten en vínculos al escribirlas o pegarlas.
- Las tareas completadas se muestran atenuadas y tachadas.
- Las viñetas y las casillas de tareas se adaptan al tamaño del texto y se ven nítidas aunque aumentes la escala de la pantalla.
- Se agregó espacio entre las listas, el texto y las imágenes.
- Se cambió la viñeta predeterminada de las listas de círculo a cuadrado.
- Al presionar Backspace al principio de una línea de lista, la línea se mueve un nivel hacia fuera, y en el primer nivel se quita la lista.
- Se agregaron 'Copiar formato' y 'Pegar formato' al menú contextual del texto para que puedas aplicar el formato de los caracteres y las viñetas en otras notas.
- Se ampliaron los colores de nota de 8 a 16.
- Se ampliaron las muestras de color del texto a 100, ordenadas por tono.
- Se agregó 'Más colores' al color del texto y al color de la nota. Puedes elegir cualquier color o escribir un código de color, y los colores usados se muestran en 'Recientes'.
- El botón de color del texto muestra el color actual de las letras.
- Al elegir 'Predeterminado' en el color del texto, se quita el color asignado y el texto toma automáticamente un color acorde con el de la nota.
- Si con el nuevo color de la nota el texto deja de verse, su color cambia automáticamente a uno legible del mismo tono.
- Ahora puedes seleccionar con un clic y abrir con doble clic las notas plegadas en icono y las carpetas de notas, igual que los iconos del escritorio.
- Puedes agregar iconos a la selección uno a uno manteniendo presionada la tecla Ctrl, o indicar un rango con Shift.
- El área de selección que arrastras desde un espacio vacío del escritorio también incluye los iconos de notas y de carpetas.
- Puedes seleccionar iconos de archivos y de notas del escritorio y moverlos juntos arrastrándolos.
- Los iconos seleccionados se abren con Enter y se eliminan con Delete, que envía los archivos a la Papelera de reciclaje de Windows y las notas a la Papelera de notas.
- También se eliminan si arrastras los iconos seleccionados al icono de la Papelera de reciclaje de Windows.
- Al hacer doble clic en el icono de una carpeta de notas se abre la ventana de la carpeta, donde puedes ver las notas como iconos, lista o cuadrícula.
- Se movió 'Mostrar notas en el escritorio' al menú contextual del icono de carpeta.
- Si arrastras un icono de nota a una ventana de carpeta abierta, la nota pasa a esa carpeta.
- Se agregó 'Eliminar carpeta' al menú contextual del icono de carpeta de notas.
- Las notas eliminadas se pueden restaurar desde la Papelera durante 30 días y después desaparecen definitivamente.
- La Papelera también se puede ver como iconos, lista o cuadrícula, y al hacer doble clic en un elemento se muestran su contenido, quién lo eliminó, cuándo y el tiempo restante.
- Se agregó 'Eliminar' al menú contextual de las notas plegadas.
- Se integró 'Copias recibidas' de la configuración en 'Restaurar copia de seguridad', que ahora también se abre desde los PC participantes.
- En 'Restaurar copia de seguridad' puedes elegir un archivo de copia de seguridad directamente o arrastrarlo a la ventana.
- Los PC participantes también pueden empezar a compartir a partir de un archivo de copia de seguridad.
- Se agregó 'Velocidad de animación' a la configuración para ajustar de 0.5× a 2× la rapidez con que las notas se pliegan y despliegan.
- Los campos numéricos de la configuración y de la ventana de conexión solo aceptan cifras y puntos, y la unidad se muestra fuera del campo.
- En la lista de carpetas, las carpetas privadas se muestran con un candado del color de la carpeta.
- Los títulos del historial de cambios se muestran como 'Editada por Jiwoo'.
- Se centró verticalmente el texto de los mensajes de una sola línea con respecto al icono.
- En las versiones 1.0.3 y anteriores, los niveles de las listas se ven más anchos, todas las viñetas se muestran como cuadrados y los números, como texto normal.
- Si el PC compartido tiene la versión 1.0.3 o anterior, no se puede usar la Papelera.

## 1.0.3
- Si estableces una contraseña al empezar a compartir, solo pueden unirse los PC que la conozcan.
- Las versiones 1.0.2 y anteriores no pueden unirse a notas compartidas con contraseña.
- Al unirte, se muestran automáticamente los PC que están compartiendo en la red local.
- Si cambia la dirección del PC compartido u otro PC pasa a ser el PC compartido, la conexión se restablece automáticamente.
- Aunque se pierda la conexión con el PC compartido, puedes crear notas nuevas y editar las que recibiste.
- Al volver a conectarte, puedes decidir si lo que escribiste mientras tanto se sube como notas privadas, se elimina o se deja para más tarde.
- El aviso de que estás viendo una copia se muestra en una sola línea encima de la lista.
- Las notas que otras personas crean mientras estás sin conexión ya no se amontonan en un mismo punto del escritorio, sino que se agregan como ocultas.
- Al desinstalar la aplicación, puedes elegir si también se eliminan los datos de las notas.
- Las notas plegadas en icono y las carpetas de notas se alinean en la misma cuadrícula y con el mismo tamaño que los iconos del escritorio.
- Si cambias el tamaño de los iconos del escritorio, el de los iconos de notas y de carpetas se ajusta automáticamente.
- En el menú contextual del escritorio, 'Nueva nota' pasó a llamarse 'Agregar nueva nota' y se creó la opción 'Agregar carpeta de notas'.
- Puedes cambiar el nombre de las carpetas de notas directamente en su icono.
- Si arrastras una nota plegada en icono hasta un icono de carpeta, la nota pasa a esa carpeta.
- Se redondearon las esquinas del icono de carpeta abierta.
- Una nota que otra persona está editando no se puede hacer privada ni mover a una carpeta privada.
- Se corrigió un problema por el que un vínculo cuyo nombre terminaba en punto o espacio abría un programa sin pedir confirmación.
- Se corrigió un problema por el que parte del texto de una nota con los símbolos < > desaparecía en otros PC.
- Se corrigió un problema por el que, al volver a escribir tras dejar el cursor mucho tiempo en una nota, se sobrescribían los cambios que otra persona había hecho entretanto.
- Se corrigió un problema por el que una nota restaurada en el PC compartido, al deshacer su eliminación o desde el historial, se abría en una ventana vacía y no se podía editar.
- Se corrigió un problema por el que, al hacer privada una carpeta, se restablecían la posición y el estado plegado de sus notas.
- Se corrigió un problema por el que, al recuperarse la conexión, el texto que no se había enviado acababa en otra nota o sobrescribía texto nuevo.
- Se corrigió un problema por el que una nota que estaba en un monitor desconectado desaparecía fuera de la pantalla al plegarla.
- Se corrigió un problema por el que la aplicación se abría dos veces si se ejecutaba de nuevo cuando ya estaba en marcha.
- Se corrigió un problema por el que cambiar en la configuración la forma de las notas plegadas no afectaba a las que ya estaban plegadas.
- Se corrigió un problema por el que, al cerrar la aplicación justo después de escribir, no se guardaba el último texto.
- Se corrigió un problema por el que el historial de las notas eliminadas en una carpeta privada se volvía visible para otras personas después de hacer pública la carpeta o quitarla.
- Se corrigió un problema por el que, al usar dos PC con el mismo nombre, apagar uno interrumpía la edición en el otro.
- Se corrigió un problema por el que los cambios de un PC que perdía la conexión mientras editaba no quedaban en el historial.
- Se corrigió un problema por el que el PC compartido se quedaba bloqueado un rato al recibir textos largos con un formato concreto.

## 1.0.2
- Cuando otra persona edita una nota, se muestra una notificación en la esquina inferior derecha de la pantalla, que puedes activar o desactivar en Configuración > Notificaciones.
- Puedes ver las notas eliminadas en la ventana del historial y restaurarlas como notas nuevas.
- Al hacer clic en el botón con el número de notas, la lista pasa por todas, visibles y ocultas, en ese orden.
- Las notas recuerdan por separado su posición plegada y desplegada.
- Puedes arrastrar una nota a cualquiera de los cuatro bordes de la pantalla o al límite entre monitores para acoplarla como pestaña.
- Si activas el menú contextual en la configuración, puedes crear desde el menú de un archivo o carpeta una nota nueva con su vínculo.
- Se reorganizó la ventana de configuración por secciones.
- Se agregó una opción para instalar automáticamente las versiones nuevas al iniciar, desactivada de forma predeterminada.
- Después de compartir desde una copia y volver al PC compartido original, puedes importar desde 'Copias recibidas' las notas escritas mientras tanto.
- Aunque te conectes alternando entre varios PC compartidos, solo se conserva una copia por cada PC compartido.
- Se cambió a メミメモ el nombre de la aplicación en la interfaz en japonés.
- Se corrigió un problema por el que, al actualizar desde la aplicación, una nota se ocultaba del escritorio.
- Se corrigió un problema por el que una nota acoplada a un borde seguía por encima de las demás ventanas después de desplegarla.
- Se corrigió un problema por el que aparecía un recuadro semitransparente alrededor de los iconos plegados y de las notificaciones.
- Se corrigió un problema por el que una ventana pequeña aparecía un instante al abrir la configuración.
- Se corrigió un problema por el que el campo de frecuencia de copia de la configuración se veía cortado.
- Se corrigió un problema por el que las notas ya importadas desde una copia volvían a mostrarse en la lista.
- Se corrigió un problema por el que el texto de los mensajes se partía en lugares poco naturales.
- Se corrigió un problema por el que la barra de tareas mostraba SyncNotes como nombre de la aplicación. En los PC actualizados, el cambio se aplica después de volver a iniciar sesión en Windows.
- Se reforzó la seguridad al procesar notas y vínculos enviados desde otros PC.

## 1.0.1
- Las notificaciones de notas nuevas se muestran en la esquina inferior derecha de la pantalla, sin importar la configuración de notificaciones de Windows.
- No se puede eliminar una nota que otra persona está editando, y si lo intentas, una ventana te explica el motivo.
- Se corrigió un problema por el que una nota que solo tenía imágenes se mostraba como 'nota vacía'.
- Se rehízo el menú contextual de las notas y se agregaron opciones para copiar y guardar imágenes.
- Se simplificó la ventana de participantes.
- Al plegar una nota con imágenes, su icono muestra la imagen en miniatura.
- Si el PC compartido ya no se puede usar, otro PC puede pasar a ser el PC compartido desde Configuración > Copias > 'Copias recibidas'.
- Desde 'Copias recibidas' puedes importar las notas que no están en el PC compartido.
- Al eliminar una carpeta privada, sus notas no se hacen públicas.
- Se corrigió un problema por el que aparecía 'Deshacer' en notas que no se habían eliminado.

## 1.0.0
- Se cambió el nombre de la aplicación de SyncNotes a 'MemilMemo' y se creó un icono nuevo.
- Cuando otra persona crea una nota nueva o hace pública una nota, se muestra una notificación que puedes desactivar en Configuración > Notas.
- En la configuración puedes elegir si las notas nuevas se crean con la visibilidad 'Todos' o 'Privada'.
- Aunque el PC compartido esté apagado, los PC participantes pueden consultar las últimas notas que recibieron.
- La copia de seguridad automática viene activada de forma predeterminada, y desde Configuración > Copias puedes restaurar las notas al punto que elijas.
- Si el archivo de notas está dañado, al iniciar se muestra una ventana que pregunta si quieres restaurar una copia de seguridad.
- Puedes deshacer al instante la eliminación de una nota, y lo que escribas sin conexión se envía al volver a conectarte.
- El estado de la conexión se muestra siempre en la parte inferior de la ventana principal.
- Se simplificaron la ventana de conexión, la configuración, el menú de la bandeja y el visor de imágenes.
- Las letras se muestran más suaves.
- Puedes usar las funciones principales con el teclado, por ejemplo Ctrl+N para crear una nota y Ctrl+F para buscar.
"""
