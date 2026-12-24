(() => {
  'use strict';

  const { API_BASE, ENDPOINTS } = window.APP_CONFIG;
  const $ = id => document.getElementById(id);

  const element = (tag, text) => {
    const node = document.createElement(tag);

    if (text !== undefined) {
      node.textContent = text;
    }

    return node;
  };

  const getJson = async endpoint => {
    const response = await fetch(API_BASE + endpoint, {
      credentials: 'same-origin'
    });

    if (response.status === 401) {
      window.location.assign('login.html');
      throw new Error('Authentication required');
    }

    const data = await response.json().catch(() => ({}));

    if (!response.ok || !data.success) {
      throw new Error(data.message || 'Request failed');
    }

    return data;
  };

  // --------------------------------------------------
  // IMAGE-SPECIFIC METRICS
  // --------------------------------------------------

  const renderMetrics = evaluation => {

    const container = $('metrics');
    const note = $('metricsNote');

    container.replaceChildren();

    if (!evaluation || !evaluation.available) {

      note.textContent =
        'Generate a caption to see image-specific evaluation results.';

      return;
    }

    const metrics = evaluation.metrics || {};

    const names = {
      caption_word_count: 'Caption Words',
      detected_object_count: 'Detected Objects',
      mentioned_object_count: 'Objects Mentioned',
      unmentioned_object_count: 'Objects Not Mentioned',
      object_mention_coverage: 'Object Mention Coverage'
    };

    Object.entries(names).forEach(([key, label]) => {

      const card = element('div');

      const value = metrics[key];

      let formatted = 'N/A';

      if (Number.isFinite(value)) {

        formatted = key === 'object_mention_coverage'
          ? `${value.toFixed(2)}%`
          : String(value);

      }

      card.append(
        element('dt', label),
        element('dd', formatted)
      );

      container.append(card);

    });

    note.textContent =
      evaluation.notice ||
      'Metrics are calculated from the currently uploaded image.';
  };


  // --------------------------------------------------
  // IMAGE-SPECIFIC OBJECT COMPARISON MATRIX
  // --------------------------------------------------

  const renderMatrix = evaluation => {

    const table = $('matrix');

    table.replaceChildren();

    const matrix = evaluation?.confusion_matrix;

    if (
      !evaluation ||
      !evaluation.available ||
      !matrix ||
      !Array.isArray(matrix.objects)
    ) {

      const row = element('tr');

      const cell = element(
        'td',
        'Generate a caption to see the object comparison matrix.'
      );

      cell.colSpan = 4;

      row.append(cell);
      table.append(row);

      return;
    }

    // Matrix heading.

    const heading = element('tr');

    const headingCell = element(
      'th',
      'Uploaded Image: Object-Caption Comparison'
    );

    headingCell.colSpan = 4;

    heading.append(headingCell);

    const header = element('tr');

    [
      'Detected Object',
      'Detected',
      'Mentioned in Caption',
      'Result'
    ].forEach(label => {

      header.append(
        element('th', label)
      );

    });

    table.append(heading, header);

    if (!matrix.objects.length) {

      const row = element('tr');

      const cell = element(
        'td',
        'No objects were detected in this image.'
      );

      cell.colSpan = 4;

      row.append(cell);
      table.append(row);

      return;
    }

    matrix.objects.forEach(object => {

      const row = element('tr');

      row.append(
        element('td', object.object || 'Unknown'),
        element('td', 'Yes'),
        element(
          'td',
          object.mentioned_in_caption ? 'Yes' : 'No'
        ),
        element(
          'td',
          object.result || 'Not evaluated'
        )
      );

      table.append(row);

    });

    // Summary.

    const summary = element('tr');

    const summaryCell = element(
      'td',
      `Matched: ${matrix.true_positive ?? 0} | Not mentioned: ${matrix.false_negative ?? 0}`
    );

    summaryCell.colSpan = 4;

    summary.append(summaryCell);

    table.append(summary);

  };


  // --------------------------------------------------
  // DETECTED OBJECTS
  // --------------------------------------------------

  const renderObjectAnalysis = analysis => {

    const note = $('objectNote');
    const results = $('objectResults');
    const list = $('objectList');

    results.hidden = true;
    list.replaceChildren();

    if (!analysis) {

      note.textContent =
        'Generate a caption to see detected objects.';

      note.hidden = false;

      return;
    }

    if (!analysis.available) {

      note.textContent =
        analysis.message || 'Object detection is unavailable.';

      note.hidden = false;

      return;
    }

    const objects = Array.isArray(analysis.objects)
      ? analysis.objects
      : [];

    note.hidden = true;
    results.hidden = false;

    $('objectCount').textContent =
      String(analysis.object_count ?? objects.length);

    if (!objects.length) {

      list.append(
        element(
          'p',
          'No objects were detected in this image.'
        )
      );

      return;
    }

    objects.forEach((object, index) => {

      const card = element('div');

      card.className = 'object-item mb-3';

      const label = element(
        'p',
        `${index + 1}. ${object.label || 'Unknown object'}`
      );

      label.className = 'fw-medium mb-1';

      card.append(label);

      if (
        Array.isArray(object.bbox) &&
        object.bbox.length === 4
      ) {

        const [x1, y1, x2, y2] = object.bbox;

        const coordinates = element(
          'p',
          `Bounding box: (${Number(x1).toFixed(1)}, ${Number(y1).toFixed(1)}) – (${Number(x2).toFixed(1)}, ${Number(y2).toFixed(1)})`
        );

        coordinates.className =
          'small text-soft mb-0';

        card.append(coordinates);

      }

      list.append(card);

    });

    if (analysis.image_width && analysis.image_height) {

      list.append(
        element(
          'p',
          `Image dimensions: ${analysis.image_width} × ${analysis.image_height} pixels`
        )
      );

    }

  };


  // --------------------------------------------------
  // CAPTION HISTORY ROW
  // --------------------------------------------------

  const historyRow = ({
    caption,
    image,
    createdAt
  }) => {

    const row = element('tr');

    const thumb = element(
      image ? 'img' : 'span'
    );

    thumb.className = 'thumb';

    if (image) {

      thumb.src = image;
      thumb.alt = '';

    }

    const first = element('td');

    first.append(thumb);

    const date = new Date(createdAt);

    row.append(
      first,
      element('td', caption),
      element(
        'td',
        date.toLocaleDateString(undefined, {
          day: 'numeric',
          month: 'short',
          year: 'numeric'
        })
      ),
      element(
        'td',
        date.toLocaleTimeString(undefined, {
          hour: '2-digit',
          minute: '2-digit'
        })
      )
    );

    return row;

  };


  // --------------------------------------------------
  // RECEIVE NEW CAPTION RESULTS
  // --------------------------------------------------

  document.addEventListener(
    'caption:created',
    event => {

      const data = event.detail;

      // Update caption history.

      $('historyEmpty').hidden = true;

      $('historyBody').prepend(
        historyRow(data)
      );

      // Update image-specific metrics.

      renderMetrics(data.imageEvaluation);

      // Update image-specific comparison matrix.

      renderMatrix(data.imageEvaluation);

      // Update detected objects.

      renderObjectAnalysis(data.objectAnalysis);

    }
  );


  // --------------------------------------------------
  // LOAD CAPTION HISTORY
  // --------------------------------------------------

  const loadHistory = async () => {

    try {

      const items = (
        await getJson(ENDPOINTS.history)
      ).history.map(history => ({

        caption: history.caption,

        image: history.image_url,

        createdAt: history.created_at

      }));

      $('historyBody').replaceChildren(
        ...items.map(historyRow)
      );

      $('historyEmpty').hidden =
        $('historyBody').children.length > 0;

    } catch (error) {

      console.error(
        'History loading error:',
        error
      );

      $('historyEmpty').textContent =
        'History couldn’t be loaded. Refresh to try again.';

      $('historyEmpty').hidden = false;

    }

  };


  // --------------------------------------------------
  // INITIAL DASHBOARD STATE
  // --------------------------------------------------

  renderMetrics(null);

  renderMatrix(null);

  renderObjectAnalysis(null);

  loadHistory();

})();