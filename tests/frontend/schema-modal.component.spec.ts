import '@angular/compiler'
import { describe, it, expect } from 'vitest'
import { SchemaModalComponent } from '../../frontend/src/app/components/schema-modal/schema-modal.component'

describe('SchemaModalComponent', () => {
  it('should return form title from tempData.json format', () => {
    const component = new SchemaModalComponent()
    component.schema = [
      {
        language: [
          {
            title: 'My Form Title',
            lng: 'en'
          }
        ]
      }
    ]
    expect(component.getFormTitle()).toBe('My Form Title')
  })

  it('should fallback to old schema title if default exists', () => {
    const component = new SchemaModalComponent()
    component.schema = {
      title: {
        default: 'Old Title'
      }
    }
    expect(component.getFormTitle()).toBe('Old Title')
  })

  it('should return language', () => {
    const component = new SchemaModalComponent()
    component.schema = [
      {
        language: [
          {
            lng: 'fr'
          }
        ]
      }
    ]
    expect(component.getFormLanguage()).toBe('fr')
  })

  it('should return version', () => {
    const component = new SchemaModalComponent()
    component.schema = [
      {
        version: '1.2.3'
      }
    ]
    expect(component.getFormVersion()).toBe('1.2.3')
  })

  it('should count questions', () => {
    const component = new SchemaModalComponent()
    component.schema = [
      {
        question: [
          { order: 1, title: 'Q1' },
          { order: 2, title: 'Q2' }
        ]
      }
    ]
    expect(component.getFormQuestionsCount()).toBe(2)
  })

  it('should format JSON schema', () => {
    const component = new SchemaModalComponent()
    component.schema = { foo: 'bar' }
    const formatted = component.formatJsonSchema()
    expect(formatted).toContain('"foo": "bar"')
  })

  it('should emit closed onEscapeKey if visible', () => {
    const component = new SchemaModalComponent()
    component.visible = true
    let closedEmitted = false
    component.closed.subscribe(() => {
      closedEmitted = true
    })
    component.onEscapeKey()
    expect(closedEmitted).toBe(true)
  })

  it('should not emit closed onEscapeKey if not visible', () => {
    const component = new SchemaModalComponent()
    component.visible = false
    let closedEmitted = false
    component.closed.subscribe(() => {
      closedEmitted = true
    })
    component.onEscapeKey()
    expect(closedEmitted).toBe(false)
  })

  it('virtualizes huge 40,000-question schemas and bounds inline JSON preview', () => {
    const component = new SchemaModalComponent()
    const questions = Array.from({ length: 40000 }, (_, i) => ({
      order: String(i + 1),
      title: `Question ${i + 1}`,
      input_type: i < 2500 ? '2' : '1',
      answer_option: i < 2500 ? [{ _id: '1', name: 'Yes' }, { _id: '2', name: 'No' }] : []
    }))
    component.schema = [{
      version: '1.0.0',
      question: questions,
      language: [{ lng: 'en', title: 'Stress 40k', question: questions }],
      syncStatus: { questions }
    }]

    expect(component.getFormQuestionsCount()).toBe(40000)
    expect(component.getFormOptionsCount()).toBe(5000)
    // Only the visible virtual window is rendered, never all 40,000 items
    expect(component.visibleQuestions.length).toBeLessThan(25)
    expect(component.visibleQuestions.length).toBeGreaterThan(0)
    // Inline JSON preview is bounded rather than formatting 50MB
    expect(component.isJsonTruncated).toBe(true)
    const preview = component.formatJsonSchema()
    expect(preview.length).toBeLessThan(30000)
    expect(preview).toContain('more questions omitted')

    // Filtering narrows the virtualized list accurately
    component.applyFilter('39999')
    expect(component.filteredQuestions.length).toBe(1)
    expect(component.visibleQuestions[0].order).toBe('39999')
  })
})
